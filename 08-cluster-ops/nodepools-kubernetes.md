# Nodepools Kubernetes et impact sur namespaces, pods et réseau

## 1. Ce qu'est un nodepool (et ce qu'il n'est pas)

Un **nodepool** est un groupe de nœuds worker homogènes : même type de machine, même image, même ensemble de labels et de taints. On en crée typiquement plusieurs pour différencier le matériel (GPU, forte mémoire), le coût (spot ou prémontable contre on-demand) ou l'équipe propriétaire.

Point clé : tous les nodepools partagent **le même plan de contrôle** (API server, etcd, scheduler). Créer un nodepool n'ajoute aucune "sous-partie" au cluster : cela ajoute seulement des nœuds supplémentaires, marqués par des labels et d'éventuels taints, visibles par tout le monde via `kubectl get nodes`.

```bash
# Les nœuds des différents nodepool apparaissent tous dans la même liste
kubectl get nodes -L node.kubernetes.io/instance-type,topology.kubernetes.io/zone
```

## 2. Namespaces : aucun lien avec les nodepools

Les **namespaces sont une partition logique** des objets du cluster (Pods, Services, ConfigMaps, RBAC...). Ils ne sont rattachés à **aucun** nœud ni nodepool.

- Un même namespace contient des pods qui peuvent atterrir sur n'importe quel nodepool du cluster.
- Deux nodepools ne créent jamais deux jeux de namespaces : la liste (`kubectl get ns`) est identique quel que soit le nœud depuis lequel on interroge l'API, puisque l'API est unique.
- Inversement, un nodepool ne porte aucun namespace : c'est un concept d'infrastructure, le namespace est un concept d'API.

Le nommage peut prêter à confusion ("node" et "namespace"), mais les deux plans sont totalement découplés.

## 3. Attribution des pods : le scheduler décide, les labels et taints orientent

Par défaut, un pod peut être programmé sur **n'importe quel nœud** de n'importe quel nodepool. Le scheduler cherche simplement un nœud dont les ressources suffisent (CPU, mémoire) et dont les règles de placement sont respectées.

Pour diriger les pods vers un nodepool précis, on combine trois mécanismes, du plus simple au plus strict :

### a) nodeSelector : filtre par label

```yaml
spec:
  nodeSelector:
    workload: gpu   # le nodepool GPU pose ce label sur ses nœuds
```

Contrainte souple : si aucun nœud ne porte le label, le pod reste `Pending`.

### b) nodeAffinity : expression plus riche

```yaml
spec:
  affinity:
    nodeAffinity:
      requiredDuringSchedulingIgnoredDuringExecution:
        nodeSelectorTerms:
        - matchExpressions:
          - key: workload
            operator: In
            values: [gpu]
      preferredDuringSchedulingIgnoredDuringExecution:
      - weight: 1
        preference:
          matchExpressions:
          - key: topology.kubernetes.io/zone
            operator: In
            values: [europe-west1-b]
```

### c) Taints et tolerations : interdire par défaut, autoriser explicitement

C'est le mécanisme recommandé pour rendre un nodepool "réservé" :

```bash
# Sur le nodepool GPU, un taint repousse tout pod qui ne le tolère pas
kubectl taint nodes node-gpu-1 workload=gpu:NoSchedule
```

```yaml
# Seuls les pods qui tolèrent le taint peuvent y atterrir
spec:
  tolerations:
  - key: workload
    operator: Equal
    value: gpu
    effect: NoSchedule
```

En pratique, une configuration saine combine les deux sens : **affinité** vers le nodepool voulu et **taint** sur ce nodepool pour bloquer les autres pods. On y ajoute souvent `topologySpreadConstraints` pour répartir la charge entre zones.

À retenir : l'attribution est toujours faite **par pod**, jamais par namespace. Si l'on veut "tous les pods du namespace prod sur le nodepool dédié", il faut soit poser la contrainte dans chaque template de pod, soit l'injecter automatiquement via un **mutating webhook** (KYverno, OPA Gatekeeper, ou le webhook natif de certaines distributions).

## 4. Isolation réseau : les nodepools n'isolent rien par défaut

Créer plusieurs nodepools **ne crée aucune frontière réseau**. Dans la plupart des clusters, le CNI (Calico, Cilium, ou le CNI managé du cloud) installe un réseau virtuel **plat** : tout pod peut joindre tout autre pod par IP, quel que soit le nodepool, sauf politique explicite contraire.

Conséquence : le nodepool apporte une isolation de **calcul** (CPU, mémoire, matériel), pas de **réseau**. Pour isoler, il faut agir à un autre niveau :

| Besoin | Outil | Portée |
| --- | --- | --- |
| Interdire les flux pod à pod | `NetworkPolicy` (API Kubernetes) | Règles L3/L4 par namespace, label ou CIDR |
| Politiques avancées L7, chiffrement | CNI spécialisé (Cilium, Calico eBPF) | Segmenter aussi par nodepool si besoin |
| Cloisonnement fort au niveau IP | Nodepools dans des sous-réseaux différents | Le CNI alloue les IP des pods selon le sous-réseau du nœud (GKE, EKS, AKS) |
| Isolation administrative | RBAC et namespaces | Qui peut faire quoi, indépendant du réseau |

Deux précisions importantes :

- La séparation par sous-réseau ou VPC au niveau du nodepool limite la **topologie réseau** (qui peut joindre quelle plage IP), mais seule une `NetworkPolicy` contrôle les **autorisations de flux** au sein du cluster.
- Les taints et les labels n'ont **aucun** effet réseau : ils ne jouent que sur la programmation des pods.

### Exemple : cloisonner deux namespaces avec une NetworkPolicy

```yaml
# Dans le namespace "backend" : n'accepter que les pods de "frontend"
apiVersion: networking.k8s.io/v1
kind: NetworkPolicy
metadata:
  name: allow-frontend-only
  namespace: backend
spec:
  podSelector: {}
  policyTypes: [Ingress]
  ingress:
  - from:
    - namespaceSelector:
        matchLabels:
          kubernetes.io/metadata.name: frontend
```

Cette règle fonctionne indépendamment du nodepool sur lequel les pods tournent.

## 5. Schéma récapitulatif

```mermaid
flowchart TD
  api["API server unique"] --> sched["Scheduler"]
  sched -->|"lit labels, taints, affinités"| n1["Nodepool A : labels prod, taint workload=prod"]
  sched --> n2["Nodepool B : labels gpu, taint workload=gpu"]
  ns1["Namespace frontend"] -->|"pods orientés par nodeSelector"| n1
  ns2["Namespace ml"] -->|"pods tolérant le taint gpu"| n2
  n1 <-.->|"réseau plat : tout pod peut joindre tout pod
  sauf NetworkPolicy"| n2
```

## 6. Résumé en trois lignes

- **Namespaces** : partition logique de l'API, jamais liée à un nodepool ; tous les nodepools partagent le même espace de namespaces.
- **Attribution des pods** : décidée pod par pod par le scheduler ; on oriente avec `nodeSelector`, `nodeAffinity`, et on réserve avec des taints et tolerations.
- **Réseau** : les nodepools n'isolent rien ; l'isolation passe par des `NetworkPolicy`, un CNI avancé, ou une séparation de sous-réseaux au niveau de l'infrastructure.

## 7. Pièges courants

- Croire que "namespace dédié" ou "nodepool dédié" suffit à isoler : sans NetworkPolicy, le trafic pod à pod traverse librement les nodepools.
- Poser un taint sans mettre d'affinité équivalente : les pods tolérants peuvent alors se répartir partout, y compris sur les autres nodepools.
- Oublier d'ajouter le taint `node.kubernetes.io/...:NoSchedule` qu'un nodepool spot crée parfois automatiquement : les pods y migrent sans prévenir lors des évictions spot.
- Écrire une NetworkPolicy sans `policyTypes` ni `ingress` bien formé : dans certains CNI, une politique vide bloque tout le trafic entrant du pod ciblé.
