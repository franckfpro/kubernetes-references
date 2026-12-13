# Runbook : Node NotReady

## Symptômes

- `kubectl get nodes` montre un node en `NotReady`, avec des conditions autres que `Ready: True`.
- Les Pods du node passent en `Unknown` ou `Terminating`, les Services voient leurs Endpoints se vider (indisponibilité partielle si plusieurs réplicas restent ailleurs).
- Les contrôleurs (Deployment, StatefulSet) recréent les Pods sur d'autres nodes après le timeout du controller-manager (~5 min, via la toleration `not-ready` par défaut).

```bash
kubectl get nodes
kubectl get node <node> \
  -o custom-columns='NAME:.metadata.name,STATUS:.status.conditions[-1].type,READY:.status.conditions[-1].status,AGE:.status.conditions[-1].lastHeartbeatTime'
kubectl get pods -A -o wide --field-selector spec.nodeName=<node>
```

## Diagnostic en 6 commandes

Les trois premières se font depuis le cluster, les suivantes nécessitent un accès au node (SSH, kubectl debug node, console du fournisseur).

```bash
# 1. Conditions et dernière communication
kubectl describe node <node> | sed -n '/Conditions:/,/Addresses/p'
# Le champ lastHeartbeatTime indique depuis quand le node ne répond plus.

# 2. Le kubelet est-il joignable via le serveur API ?
kubectl get --raw "/api/v1/nodes/<node>/proxy/healthz"

# 3. Pods système du node : un CNI mort isole le node en réseau
kubectl get pods -n kube-system -o wide | grep <node>

# 4. Sur le node : état du kubelet
systemctl status kubelet
journalctl -u kubelet -n 100 --no-pager

# 5. Sur le node : runtime de conteneurs et disque
systemctl status containerd
df -h /var/lib/containerd /var/log /var/lib/kubelet

# 6. Certificats (kubeadm)
kubeadm certs check-expiration
```

## Causes et corrections

### Kubelet arrêté ou en boucle

```bash
systemctl status kubelet
journalctl -u kubelet -n 100 --no-pager | grep -iE 'error|failed'
```

Causes types : kubelet tué par OOM (gros clusters avec kubelet sous-dimensionné), configuration invalide après un changement manuel, kubelet incompatible avec la version du serveur API (skew policy). Corrections : redémarrer le service, corriger la config (`/var/lib/kubelet/config.yaml`), aligner les versions.

### Certificat kubelet expiré

Signature journal : `x509: certificate has expired or is not yet valid`. Le node reste en NotReady sans event explicite côté cluster.

```bash
kubeadm certs check-expiration          # voir tout ce qui expire
kubeadm certs renew all                 # renouveler (kubeadm)
systemctl restart kubelet
```

Prévention : les certificats kubeadm expirent au bout d'un an ; la rotation est un chantier annuel à planifier, ou à automatiser.

### Pression disque (DiskPressure)

Le kubelet passe la taint `node.kubernetes.io/disk-pressure` et évince les Pods avant que le disque ne soit plein.

```bash
df -h
du -sh /var/lib/containerd/overlay2 /var/log/pods /var/lib/kubelet
# Nettoyage des images inutilisées
crictl rmi --prune
# Vérifier la rotation des logs du kubelet et des Pods
ls -lh /var/log/pods/ | head
```

Corrections : purger les images non utilisées, vérifier la rotation des logs conteneur (`containerLogMaxSize` du kubelet), agrandir le disque si le node est structurellement trop petit.

### CNI ou kube-proxy mort sur le node

Le node répond mais ses Pods sont isolés réseau : Ready peut repasser à True sans que le trafic passe.

```bash
kubectl get pods -n kube-system -o wide | grep <node>
kubectl logs -n kube-system <pod-cni-sur-le-node> --previous
# Recréer le Pod CNI du node
kubectl delete pod -n kube-system <pod-cni-sur-le-node>
```

Causes types : crash du CNI (config invalide, conflit de version après un upgrade), interfaces réseau résiduelles d'un ancien Pod, absence de la CA du registre interne pour tirer l'image CNI.

### Réseau entre le node et le serveur API

Le node tourne mais le kubelet ne joind plus l'API (heartbeat absent). Signature journal : `connection refused`, `i/o timeout`, `no route to host` vers `:6443`.

```bash
# Depuis le node
curl -k https://<apiserver>:6443/healthz
traceroute <apiserver>
```

Causes : pare-feu, route modifiée, DNS interne, SecurityGroup cloud, ou serveur API lui-même dégradé (vérifier si plusieurs nodes passent NotReady en même temps).

### Node réellement éteint ou hors service

Si le node ne répond plus du tout (SSH impossible, console cloud indisponible), le plan est le retrait et le remplacement : drain par l'API (`--force` puisque le node ne répond pas), suppression, reprovisionnement.

```bash
kubectl drain <node> --ignore-daemonsets --delete-emptydir-data --force --grace-period=0
kubectl delete node <node>
```

## Distinguer les pannes globales des pannes locales

Plusieurs nodes NotReady en même temps change le diagnostic :

- Tous les nodes, y compris ceux du control plane : panne du serveur API, du réseau du cluster, ou du fournisseur cloud (une zone). Regarder le control plane avant les nodes.
- Tous les nodes workers : problème de configuration déployée en masse (CNI mis à jour, security group modifié).
- Un seul node : panne locale (disque, kubelet, certificat), le cas le plus simple.

## Mesures d'urgence

- Vérifier la capacité résiduelle : les Pods basculent sur les autres nodes, qui peuvent saturer. `kubectl top nodes` et `kubectl get hpa -A` en priorité.
- Augmenter temporairement la capacité si le cluster est sous-dimensionné pour absorber la bascule (node pool, autoscaler).
- Ne pas forcer un `kubectl delete node` avant le drain, sauf node certainement mort : les Pods en cours sont perdus sans grâce.
- Une fois le node réparé : `kubectl uncordon <node>` et vérifier que les Pods système (CNI, kube-proxy) tournent avant de laisser les charges revenir.

## Prévention

- Rotation automatisée des certificats kubeadm (chantier annuel explicite, ou renouvellement automatique via kubelet).
- Alertes sur les conditions de node (MemoryPressure, DiskPressure, Ready=False) via kube-state-metrics, et sur le lastHeartbeatTime.
- Surveillance de l'espace disque sur `/var/lib/containerd` et `/var/log/pods` : c'est la première cause de dégradation progressive.
- `containerLogMaxSize` et rotation des logs conteneur configurés explicitement.
- Des PDB et plusieurs réplicas par application critique : un node qui tombe ne doit pas entraîner d'indisponibilité.
- Un exercice de panne réel (chaos engineering léger : drainer volontairement un node en staging) pour valider les bascules.
- La procédure de remplacement d'un node documentée (join, CNI, labels, taints) : le jour de l'incident n'est pas le moment de redécouvrir les étapes.

## Liens

- Fiche node-management.md (cordon, drain, taints, cycle de vie)
- Fiche etcd-backup-restore.md (sauvegarde avant toute intervention lourde)
- Fiche troubleshooting.md (arbre de décision général)
- Runbook imagepullbackoff.md (si l'image CNI ne se tire pas)
- https://kubernetes.io/docs/concepts/architecture/nodes/
