# Gestion des nodes

## Contexte

La gestion des nodes couvre leur cycle de vie : ajout, maintenance, retrait, dépannage. Les opérations clés sont le drain (vidage propre avant maintenance), la gestion des taints (éloigner ou attirer les workloads) et le suivi des conditions du node (pression mémoire, disque). Sur les clusters managés, l'essentiel passe par les node pools ; sur du kubeadm, par les commandes de join et de drain.

## Lister et comprendre ses nodes

```bash
kubectl get nodes -o wide
kubectl get nodes -o jsonpath='{range .items[*]}{.metadata.name}{"\t"}{.metadata.labels.node\.kubernetes\.io/instance-type}{"\t"}{.status.nodeInfo.kubeletVersion}{"\n"}{end}'

# Conditions et capacité détaillées
kubectl describe node <node>
kubectl describe node <node> | sed -n '/Conditions:/,/Allocated/p'
kubectl describe node <node> | sed -n '/Allocated resources/,/^Events/p'

# Rôles (labels) et taints
kubectl get nodes --show-labels | tr ',' '\n' | grep -E 'role|taint' | head
kubectl get node <node> -o jsonpath='{.spec.taints}'
```

Conditions à surveiller : `Ready` (kubelet joignable), `MemoryPressure`, `DiskPressure`, `PIDPressure`, `NetworkUnavailable`. Un node sous pression du disque évince ses Pods, avant même que les applications ne tombent.

## Cordon, drain, uncordon

Les trois opérations de maintenance :

```bash
# Cordon : interdire les nouveaux Pods, garder ceux en place
kubectl cordon <node>

# Drain : cordon + évacuer les Pods (avec arrêt propre)
kubectl drain <node> --ignore-daemonsets --delete-emptydir-data

# Uncordon : rouvrir le node aux nouveaux Pods
kubectl uncordon <node>
```

Options de drain à connaître :

- `--ignore-daemonsets` : indispensable, les DaemonSets se recréent d'eux-mêmes sur le node et le drain ne peut pas les déplacer.
- `--delete-emptydir-data` : accepte la perte des volumes éphémères (caches, tmp). Sinon les Pods qui en dépendent bloquent le drain.
- `--grace-period=-1` / `--force` : à réserver aux Pods orphelins (Pods créés hors contrôleur, Pods sur un node défaillant). Force ne laisse pas le temps au conteneur de s'arrêter proprement.
- `--pod-disruption-budgets` respectés par défaut : un PDB strict peut bloquer un drain, c'est le but. Ajouter `--disable-eviction` uniquement si l'opération doit passer malgré tout.

## Taints et tolerations

Un taint repousse les Pods d'un node ; une toleration permet à un Pod de le supporter.

```bash
# Poser un taint (effets : NoSchedule, PreferNoSchedule, NoExecute)
kubectl taint nodes <node> workload=batch\:NoSchedule
kubectl taint nodes <node> maintenance=true\:NoExecute

# Retirer un taint
kubectl taint nodes <node> workload=batch\:NoSchedule-
```

```yaml
# Toleration correspondante dans le Pod
spec:
  tolerations:
    - key: workload
      operator: Equal
      value: batch
      effect: NoSchedule
```

Taints système à connaître (posés par le control plane) :

- `node.kubernetes.io/not-ready` et `unreachable` (NoExecute) : appliqués automatiquement, avec `tolerationSeconds` par défaut sur les Pods (300 s).
- `node-role.kubernetes.io/control-plane` (NoSchedule) : isole le control plane des workloads.
- `node.kubernetes.io/disk-pressure` et autres pressions : posés par le kubelet selon les conditions.

## Labels et affinités

```bash
# Labelliser pour le routing des workloads
kubectl label node <node> nodegroup=gpu workload=ml --overwrite
kubectl label node <node> zone=eu-west-1a --overwrite

# Retirer un label
kubectl label node <node> workload-
```

Les labels servent aux `nodeSelector` et aux affinités des Pods (voir la fiche pods.md). Les labels `kubernetes.io/*` sont réservés au système : `kubernetes.io/hostname`, `topology.kubernetes.io/zone`, `node.kubernetes.io/instance-type`.

## Ajouter un node (kubeadm)

```bash
# Sur le control plane : générer un token de join
kubeadm token create --print-join-command

# Sur le nouveau node
kubeadm join <control-plane>:6443 --token <token> \
  --discovery-token-ca-cert-hash sha256:<hash>

# Vérifier l'arrivée
kubectl get nodes -w
```

Prérequis côté nouveau node : containerd installé et fonctionnel, kubelet et kubeadm à la même version mineure que le cluster, swap désactivé, ports requis ouverts (10250, 6443 côté control plane), réseau CNI joignable.

## Retirer un node

```bash
# 1. Vider le node
kubectl drain <node> --ignore-daemonsets --delete-emptydir-data

# 2. Le retirer du cluster
kubectl delete node <node>

# 3. Nettoyer sur le node lui-même (kubeadm)
kubeadm reset
rm -rf /etc/cni/net.d /var/lib/cni/   # puis redémarrer containerd

# Les Pods du node basculent sur les autres (les Pods gérés par des contrôleurs).
# Les Pods créés hors contrôleur (kubectl run) sont perdus.
```

## Suivi et détection de panne

```bash
# Santé globale
kubectl get nodes
kubectl top node

# Pod système d'un node : si le CNI ou le kube-proxy est mort, tout le node est isolé
kubectl get pods -n kube-system -o wide | grep <node>

# Événements liés au node
kubectl get events --field-selector involvedObject.kind=Node
kubectl describe node <node> | sed -n '/Events:/,$p'

# Depuis le node : état du kubelet
# systemctl status kubelet && journalctl -u kubelet -n 50
```

Un node `NotReady` suit généralement l'une de ces pistes : kubelet arrêté (`systemctl status kubelet`), certificat kubelet expiré (`kubeadm certs check-expiration`), réseau entre node et apiserver, ou pression disque extrême.

## Commandes utiles

```bash
# Vue compacte de la flotte
kubectl get nodes \
  -o custom-columns='NAME:.metadata.name,STATUS:.status.conditions[-1].type,VERSION:.status.nodeInfo.kubeletVersion,CPU:.status.capacity.cpu,MEM:.status.capacity.memory'

# Pods par node
kubectl get pods -A -o wide --field-selector spec.nodeName=<node>

# Pods non tolérants d'un taint posé à chaud (vérifier avant maintenance)
kubectl get pods -A -o json | jq '.items[] | select(.spec.tolerations == null) | .metadata.namespace + "/" + .metadata.name'

# Métadonnées et versions
kubectl get nodes -o jsonpath='{range .items[*]}{.metadata.name}{"\t"}{.status.nodeInfo.kubeletVersion}{"\t"}{.status.nodeInfo.containerRuntimeVersion}{"\n"}{end}'
```

## Pièges courants

- `kubectl drain` sans `--ignore-daemonsets` : le drain refuse de s'exécuter, erreur explicite mais surprenante. Toujours inclure l'option.
- Un drain avec des Pods sous PDB strict peut rester en attente indéfiniment : vérifier `kubectl get pdb -A` et les événements du drain, décider explicitement (attendre, ajuster le PDB, ou `--disable-eviction`).
- Pods créés avec `kubectl run` sans contrôleur : le drain les supprime sans les recréer. Les charges importantes passent toujours par un Deployment, StatefulSet ou Job.
- Retirer un node sans drain : les Pods passent en `Unknown` jusqu'au timeout du controller-manager (~5 min), période pendant laquelle les Services voient les Endpoints mourir. Toujours drainer.
- Taint `NoExecute` posé à chaud : tous les Pods non tolérants sont évincés immédiatement. Utiliser `PreferNoSchedule` ou `NoSchedule` pour tester sans impact.
- `kubeadm reset` sans nettoyage des CNI : le nouveau node hérite d'interfaces obsolètes, le CNI ne démarre pas. Nettoyer `/etc/cni/net.d` et `/var/lib/cni`.
- Certificats kubelet expirés : le node passe en `NotReady` sans event côté cluster. `kubeadm certs check-expiration` fait partie de la maintenance périodique.
- Les labels et taints posés via kubectl sur un node managé (EKS, GKE) peuvent être écrasés par le fournisseur : passer par la configuration du node pool.
- Surveiller `DiskPressure` : le kubelet évince les Pods bien avant que le disque ne soit plein, avec des messages peu explicites côté application.

## Références

- https://kubernetes.io/docs/concepts/architecture/nodes/
- https://kubernetes.io/docs/tasks/administer-cluster/safely-drain-node/
- https://kubernetes.io/docs/concepts/scheduling-eviction/taint-and-toleration/
- https://kubernetes.io/docs/reference/setup-tools/kubeadm/kubeadm-join/
