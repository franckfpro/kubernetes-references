# Architecture d'un cluster Kubernetes

## Contexte

Un cluster Kubernetes se compose de machines appelées nodes, divisées en deux plans : le control plane (plan de contrôle), qui prend les décisions globales, et les workers, qui exécutent les charges applicatives. Comprendre quel composant fait quoi est indispensable pour diagnostiquer une panne, dimensionner un cluster et sécuriser une installation.

## Vue d'ensemble

```text
                    ┌──────────── Control Plane ────────────┐
                    │                                        │
   kubectl ────────►│  kube-apiserver ◄──► etcd (état)       │
                    │       ▲  ▲                             │
                    │       │  └── controller-manager        │
                    │       └───── scheduler                 │
                    └────────────────┬───────────────────────┘
                                     │
        ┌──────────── Worker 1 ──────┴────── Worker 2 ──────────┐
        │  kubelet ◄────────────────┐   kubelet                  │
        │  kube-proxy               │   kube-proxy               │
        │  container runtime        │   container runtime        │
        │  Pods                     │   Pods                     │
        └───────────────────────────┴────────────────────────────┘
```

## Control plane

### kube-apiserver

- Point d'entrée unique de toutes les opérations : kubectl, les contrôleurs, les kubelets, les opérateurs. Tout passe par lui.
- Valide et persiste les objets dans etcd, puis publie les événements de changement (watch) aux clients.
- Gère l'authentification, l'autorisation (RBAC) et le contrôle d'admission (admission webhooks, Pod Security).
- Peut être répliqué horizontalement : chaque réplique est derrière un load balancer.

### etcd

- Base clé-valeur distribuée, seule source de vérité de l'état du cluster (desired state).
- Nécessite un nombre impair de membres pour le consensus (3 ou 5 en production).
- Critique : une sauvegarde régulière d'etcd est la seule garantie de restauration du cluster.

```bash
# Snapshot d'etcd (à exécuter sur un node du control plane)
etcdctl snapshot save /backup/etcd-snap.db \
  --endpoints=https://127.0.0.1:2379 \
  --cacert=/etc/kubernetes/pki/etcd/ca.crt \
  --cert=/etc/kubernetes/pki/etcd/server.crt \
  --key=/etc/kubernetes/pki/etcd/server.key

# Vérifier l'intégrité du snapshot
etcdctl snapshot status /backup/etcd-snap.db --write-table
```

### kube-scheduler

- Attribue chaque Pod non planifié à un node, en deux phases : filtrage (predicates, selon les ressources, les taints, l'affinité) puis notation (priorities, selon la répartition souhaitée).
- Ne lance rien lui-même : il écrit sa décision dans l'API et le kubelet l'applique.

### kube-controller-manager

- Regroupe les boucles de réconciliation : ReplicaSet (nombre de pods), Node (détection des nodes morts), Job, endpoints, PV binding, etc.
- Chaque contrôleur observe l'état actuel via l'API et agit pour converger vers l'état souhaité (desired state), principe central de Kubernetes.

### cloud-controller-manager (optionnel)

- Sépare les intégrations cloud du cœur : provisionnement des LoadBalancer, des volumes, des routes et des nodes. Utilisé uniquement sur des clusters managés ou cloud (EKS, GKE, AKS).

## Composants des nodes (workers)

### kubelet

- Agent présent sur chaque node. Surveille l'API pour les Pods qui lui sont assignés et garantit que les conteneurs tournent et restent en bonne santé.
- Applique les probes (liveness, readiness, startup) et remonte le statut du node et des Pods.

### kube-proxy

- Implémente le modèle de Service côté node : maintient les règles iptables, IPVS ou eBPF qui redirigent le trafic vers les Pods d'arrière-plan.
- Ne gère pas les paquets lui-même : il programme les règles dans le noyau.

### Runtime de conteneurs

- Exécute les conteneurs via le CRI (Container Runtime Interface). Les runtimes courants : containerd (défaut), CRI-O. Docker Engine n'est plus un runtime supporté par le kubelet depuis Kubernetes 1.24.

## Modèle de réseau

Quatre règles fondamentales :

1. Chaque Pod possède une adresse IP unique, routable dans le cluster.
2. Les Pods communiquent avec tous les autres Pods sans NAT.
3. Les nodes communiquent avec les Pods sans NAT.
4. L'IP vue par un Pod est l'IP que les autres lui voient.

Ces règles sont implémentées par un plugin CNI (Container Network Interface) : Calico, Cilium, Flannel, Weave, ou l'option cloud. Le choix du CNI conditionne les NetworkPolicies (non supportées par Flannel), le chiffrement du trafic et l'observabilité réseau.

## Images, registres et pause

- Chaque Pod récupère ses images depuis un registre (docker.io par défaut, puis registres privés via `imagePullSecrets`).
- L'image `pause` est le conteneur d'infrastructure de chaque Pod : elle détient le network namespace et maintient le Pod en vie tant que les conteneurs applicatifs redémarrent.

## Add-ons typiques

| Rôle | Exemples |
|---|---|
| CNI | Cilium, Calico, Flannel |
| DNS de cluster | CoreDNS (résout `service.namespace.svc.cluster.local`) |
| Ingress | ingress-nginx, Traefik, Envoy Gateway |
| Métriques | metrics-server, Prometheus |
| Dashboard | Kubernetes Dashboard |

## Commandes utiles

```bash
# Lister les nodes et leur rôle (control-plane ou worker)
kubectl get nodes -o wide

# Voir les composants du control plane (selon l'installation)
kubectl get pods -n kube-system

# Vérifier la santé d'un node
kubectl describe node <node> | head -30
kubectl top node

# Version de chaque composant
kubectl version
kubectl get nodes -o jsonpath='{range .items[*]}{.metadata.name}{"\t"}{.status.nodeInfo.kubeletVersion}{"\n"}{end}'

# Ports standard à connaître
# kube-apiserver : 6443 (HTTPS)
# etcd : 2379 (API client), 2380 (pair à pair)
# kubelet : 10250
# kube-proxy / health : 10256
```

## Pièges courants

- Le control plane n'est jamais client direct des workers : tout dialogue passe par l'apiserver. Un Pod bloquant l'ingress 6443 coupe l'administration du cluster sans toucher aux applications.
- etcd est le goulot de performance : trop de Pods ou d'événements avec un etcd sous-dimensionné ralentit tout le cluster, y compris les déploiements.
- Confusion fréquente : le scheduler planifie, le kubelet exécute. Un Pod en `Pending` relève du scheduler ou des ressources, un Pod en `ContainerCreating` bloqué relève du kubelet ou du runtime.
- En cluster managé (EKS, GKE, AKS), le control plane est caché par le fournisseur : seuls les workers et les add-ons sont visibles dans `kube-system`.

## Références

- https://kubernetes.io/docs/concepts/architecture/
- https://kubernetes.io/docs/concepts/overview/components/
- https://kubernetes.io/docs/concepts/cluster-administration/networking/
