# Mises à jour du cluster

## Contexte

Mettre à jour un cluster Kubernetes, c'est mettre à jour plusieurs briques qui doivent rester cohérentes : etcd, les control planes, les kubelets, kubeadm, les CNI et les opérateurs. Règle dominante : la skew policy, qui limite l'écart de version entre le serveur API et le kubelet le plus ancien. Les upgrades se font une version mineure à la fois (1.30 → 1.31, jamais 1.30 → 1.32).

## Ordre et skew policy

```text
etcd → control plane (kube-apiserver, scheduler, controller-manager) → kubelets → addons
```

Skew policy (règles de compatibilité officielles) :

- kube-apiserver : pas plus d'une version mineure d'écart avec le kubelet le plus ancien.
- kubelet : peut être plus récent que le apiserver d'au plus une version mineure (règle récente, à vérifier selon la version cible).
- kube-proxy : même version mineure que le kubelet du node.
- kubeadm : version cible du cluster.

## Avant de commencer

```bash
# Inventorier l'état actuel
kubectl get nodes -o jsonpath='{range .items[*]}{.metadata.name}{"\t"}{.status.nodeInfo.kubeletVersion}{"\t"}{.status.nodeInfo.containerRuntimeVersion}{"\n"}{end}'
kubeadm version
kubectl version

# Vérifier la santé du cluster : ne jamais upgrader un cluster qui ne va pas bien
kubectl get pods -A | grep -v Running | grep -v Completed
kubectl get nodes
kubectl get events -A --sort-by=.metadata.creationTimestamp | tail -20

# Vérifier les compatibilités : CNI, ingress, opérateurs, metrics-server, PSS
# Chaque addon a une matrice de compatibilité, à lire AVANT.
# Exemples : calico.yaml, cilium version matrix, cert-manager versions supportées

# Sauvegarder etcd et la configuration (voir etcd-backup-restore.md)
ETCDCTL_API=3 etcdctl snapshot save /backup/pre-upgrade-$(date +%Y%m%d).db \
  --endpoints=https://127.0.0.1:2379 \
  --cacert=/etc/kubernetes/pki/etcd/ca.crt \
  --cert=/etc/kubernetes/pki/etcd/server.crt \
  --key=/etc/kubernetes/pki/etcd/server.key

# Consulter les release notes de la version cible
# https://kubernetes.io/releases/patch-releases/ et le changelog de la version
```

À vérifier spécifiquement :

- Les API dépréciées dans la version cible (ex : flowcontrol v1beta, PDB v1beta supprimés en 1.25/1.26). Le composant `kubent` (kube-no-trouble) les liste automatiquement.
- Les CRDs installés : chaque opérateur a une version compatible avec la version cible.
- Les feature gates actifs : certains sont retirés ou passent en défaut à chaque version.

## Upgrade kubeadm : control plane

La procédure se fait une version mineure à la fois, et le control plane d'abord, node par node pour les workers.

```bash
# 1. Sur le premier control plane : mettre à jour kubeadm
apt-get update && apt-get install -y kubeadm=1.31.4-1.1   # version exacte cible
# ou yum install -y kubeadm-1.31.4

# 2. Vérifier le plan d'upgrade (sans l'exécuter)
kubeadm upgrade plan

# 3. Appliquer sur ce control plane
kubeadm upgrade apply v1.31.4 --etcd-upgrade=true

# 4. Mettre à jour kubelet et kubectl sur ce node
apt-get install -y kubelet=1.31.4-1.1 kubectl=1.31.4-1.1
systemctl daemon-reload && systemctl restart kubelet

# 5. Vérifier l'état du node
kubectl get node <control-plane-1>
kubectl uncordon <control-plane-1>

# 6. Répéter sur les autres control planes avec "node" au lieu de "apply"
# kubeadm upgrade node   (pas apply : le cluster est déjà à la version cible)
```

Le premier control plane porte les changements de configuration (etcd, manifests statiques). Les suivants ne font que rejoindre la nouvelle version.

## Upgrade des nodes de travail

Un node à la fois, avec drain :

```bash
# Sur le node
apt-get install -y kubeadm=1.31.4-1.1
kubeadm upgrade node           # met à jour kubelet config et kube-proxy
apt-get install -y kubelet=1.31.4-1.1
systemctl daemon-reload && systemctl restart kubelet

# Depuis le poste d'administration
kubectl drain <node> --ignore-daemonsets --delete-emptydir-data
# (ou drain avant d'upgrader, selon la stratégie : drain avant minimise l'impact applicatif)
kubectl uncordon <node>
```

Stratégie recommandée : drainer d'abord, puis upgrader, puis uncordon. La fenêtre de maintenance est plus courte pour les applications, et un node en échec d'upgrade est déjà vide.

## Clusters managés (EKS, GKE, AKS)

Le fournisseur met à jour le control plane ; les node pools suivent ensuite, manuellement ou automatiquement. Le vocabulaire change mais les principes restent :

```bash
# EKS
eksctl upgrade cluster --name mon-cluster --version 1.31 --approve
# puis upgrade des node groups (rolling update)

# GKE
gcloud container clusters upgrade mon-cluster --master --region=eu-west1
gcloud container clusters upgrade mon-cluster --node-pool=default-pool --region=eu-west1

# AKS
az aks upgrade --resource-group rg --name mon-cluster --kubernetes-version 1.31.4 --control-plane-only
```

Points d'attention managés : les versions disponibles sont une liste fournie par le fournisseur (souvent en retard de 1 à 2 versions), les addons managés (CNI, CoreDNS, kube-proxy) sont mis à jour par le fournisseur ou explicitement selon le cloud, et le drain est automatique lors du remplacement des nodes d'un node pool (avec ou sans PDB selon la configuration).

## Après l'upgrade

```bash
# Vérifications de bon fonctionnement
kubectl get nodes
kubectl get pods -A | grep -v Running | grep -v Completed
kubectl rollout status deploy -n production --all --watch=false

# Vérifier les endpoints applicatifs
kubectl get ingress,gateway -A

# Métriques et logs
kubectl top nodes
kubectl top pods -A

# addons à remettre à niveau manuellement si besoin
kubectl get ds -n kube-system          # CNI, kube-proxy
kubectl get pods -n kube-system | grep -E 'metrics-server|coredns'
```

Le kube-proxy et le CNI sont parfois à mettre à jour séparément après le control plane : leurs manifests portent la version d'API cible. Suivre les release notes du CNI et de chaque addon.

## Pièges courants

- Sauter une version mineure : le upgrade plan refuse ou casse etcd et les API. Une version à la fois, sans exception.
- Ne pas lire les release notes : les API supprimées (ex : `policy/v1beta1` en 1.25) font échouer des resources existantes au moment de l'upgrade, pas avant. Lancer `kubent` avant.
- Upgrader un cluster en état dégradé : un incident préexistant est masqué ou aggravé. Vérifier d'abord `kubectl get pods -A`.
- Oublier de remettre à niveau le CNI : le cluster est "à jour" mais le CNI utilise des API supprimées, tous les nouveaux Pods échouent à démarrer. Suivre la matrice de compatibilité.
- Upgrader tous les control planes en même temps : indisponibilité du apiserver. Toujours node par node, avec vérification entre chaque.
- `kubeadm upgrade apply` sur un control plane secondaire : erreur. La commande `node` est faite pour eux.
- Kubelet plus récent que l'apiserver au-delà d'une version mineure : le node passe en `NotReady` avec des erreurs de compatibilité, difficiles à diagnostiquer a posteriori. Respecter la skew policy dans les deux sens.
- Ne pas sauvegarder etcd avant : la restauration est le seul plan B, et elle exige un snapshot pris avant l'upgrade.
- Sur les clusters managés, ne pas vérifier les versions des addons managés (CNI, CoreDNS, kube-proxy) : le fournisseur ne les aligne pas toujours automatiquement, et l'écart provoque des échecs silencieux.
- Ne pas tester l'upgrade sur un cluster de dev ou staging d'abord : l'ordre est dev → staging → prod, jamais prod d'abord.

## Références

- https://kubernetes.io/docs/tasks/administer-cluster/kubeadm/kubeadm-upgrade/
- https://kubernetes.io/releases/version-skew-policy/
- https://kubernetes.io/blog/ (release announcements)
- https://github.com/doitintl/kube-no-trouble (kubent)
