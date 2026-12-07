# Objets Kubernetes

## Contexte

Dans Kubernetes, tout est objet : chaque ressource manipulée (Pod, Deployment, Service, Secret) est un enregistrement d'API persisté dans etcd qui déclare l'état souhaité. Le cluster travaille en permanence pour rapprocher l'état réel de cet état souhaité : c'est le principe de réconciliation, fondement de tout le reste.

## Le modèle déclaratif

Chaque objet se décrit par un manifest YAML avec quatre champs obligatoires :

```yaml
apiVersion: apps/v1        # groupe et version de l'API
kind: Deployment           # type d'objet
metadata:                  # identification : nom, namespace, labels
  name: mon-app
  namespace: production
spec:                      # état souhaité : ce que vous demandez
  replicas: 3
  selector:
    matchLabels:
      app: mon-app
  template:
    metadata:
      labels:
        app: mon-app
    spec:
      containers:
        - name: web
          image: nginx:1.27
```

- `spec` : ce que vous déclarez, la seule partie que vous pilotez.
- `status` : ce que le cluster observe et maintient à jour, en lecture seule. Ne jamais le modifier.

Différencier desired state et current state évite la plupart des malentendus : un Deployment de 3 réplicas avec 2 Pods en vie n'est pas "en erreur", il est en train de converger.

## Familles d'objets

### Workloads (charges de travail)

| Objet | Rôle | Cas d'usage |
|---|---|---|
| Pod | Plus petite unité : un ou plusieurs conteneurs partageant le réseau et le stockage | Débogage, Pods éphémères |
| Deployment | Gère des Pods sans état, avec historique de révisions et stratégies de mise à jour | API web, frontends |
| StatefulSet | Pods avec identité stable (nom, DNS, stockage) et démarrage ordonné | Bases de données, quorum |
| DaemonSet | Un Pod par node (ou sous-ensemble) | Agents de logs, CNI, monitoring |
| Job | Exécute une tâche jusqu'à son achèvement | Migration, batch |
| CronJob | Déclenche des Jobs selon un planning cron | Sauvegardes, rapports |
| ReplicaSet | Maintient N Pods identiques ; géré indirectement via Deployment | Rarement manipulé directement |

### Découverte et réseau

| Objet | Rôle |
|---|---|
| Service | IP stable et DNS pour atteindre un ensemble de Pods (ClusterIP, NodePort, LoadBalancer, ExternalName) |
| Ingress / Gateway | Routage HTTP/HTTPS externe, TLS, hôtes virtuels |
| Endpoints / EndpointSlice | Liste des IP des Pods derrière un Service |
| NetworkPolicy | Filtrage du trafic entre Pods |

### Configuration et stockage

| Objet | Rôle |
|---|---|
| ConfigMap | Configuration non sensible injectée dans les Pods |
| Secret | Données sensibles, encodées en base64 (chiffrement à la charge du cluster ou d'un outil externe) |
| PersistentVolume (PV) | Volume de stockage provisionné dans le cluster |
| PersistentVolumeClaim (PVC) | Requête de stockage par un utilisateur |
| StorageClass | Mode de provisionnement dynamique des PV |

### Sécurité et organisation

| Objet | Rôle |
|---|---|
| Namespace | Partition logique du cluster (quotas, RBAC, isolation) |
| Role / ClusterRole | Ensemble de permissions sur des ressources |
| RoleBinding / ClusterRoleBinding | Attribution d'un rôle à des utilisateurs ou comptes de service |
| ServiceAccount | Identité utilisée par les Pods pour appeler l'API |
| ResourceQuota / LimitRange | Plafonds de ressources par namespace |

## Labels, selectors et annotations

Les labels sont la colle de l'architecture : les contrôleurs trouvent leurs Pods via des sélecteurs de labels, les Services ciblent des Pods par labels, les outils filtrent par labels.

```yaml
metadata:
  labels:
    app: mon-app          # identité applicative, ciblée par selectors
    env: production
    team: pai
  annotations:            # métadonnées non ciblables, pour les outils
    kubernetes.io/change-cause: "v1.2.3 : correction bug X"
```

```bash
# Filtrer par labels
kubectl get pods -l app=mon-app,env=production
kubectl get pods --show-labels

# Annotations typiques : haproxy-ingress, cert-manager, Prometheus scraping
```

Distinction essentielle : les labels participent à la sélection, les annotations non. Une annotation sert de message aux outils et aux humains.

## Ownership et garbage collection

Les objets forment une hiérarchie de propriétaires : un Deployment possède des ReplicaSets, qui possèdent des Pods. Supprimer le propriétaire supprime les dépendants.

```bash
# Voir le propriétaire d'un Pod
kubectl get pod <pod> -o jsonpath='{.metadata.ownerReferences}'

# Supprimer un ReplicaSet sans tuer ses Pods (cas rare et risqué)
kubectl delete rs <rs> --cascade=orphan
```

Piège classique : modifier le template d'un Pod possédé par un Deployment ne fonctionne pas, les champs gérés par le propriétaire sont réinitialisés. Modifier le Deployment, pas ses descendants.

## Namespaces

- `default` : destinataire des objets sans namespace explicite.
- `kube-system` : composants internes (CoreDNS, CNI, kube-proxy).
- `kube-public`, `kube-node-lease` : usage du cluster.

Les namespaces ne fournissent pas d'isolation réseau par défaut : ils cloisonnent l'API, les quotas et le RBAC. Le cloisonnement réseau exige des NetworkPolicies. Certains objets sont globaux et vivent hors namespace : Nodes, PV, ClusterRole, StorageClass.

```bash
kubectl get pods -n production
kubectl get pods -A                      # tous les namespaces
kubectl config set-context --current --namespace=production
```

## Commandes utiles

```bash
# Créer, appliquer, comparer
kubectl apply -f manifest.yaml
kubectl apply -f ./dossier/              # récursif avec -R
kubectl diff -f manifest.yaml            # avant apply

# Générer un squelette sans créer l'objet
kubectl create deployment web --image=nginx:1.27 --dry-run=client -o yaml

# Observer les modifications
kubectl get deploy -w
kubectl rollout history deployment web
kubectl describe pod <pod>               # events en bas : première source de diagnostic

# Éditer un objet vivant (préférer apply pour la traçabilité)
kubectl edit deployment web

# Supprimer proprement
kubectl delete -f manifest.yaml
kubectl delete pods,services -l app=mon-app
```

## Pièges courants

- `kubectl apply` sans `selector` explicite en `apps/v1` est rejeté : le sélecteur de labels doit matcher le template.
- Oublier les labels sur le Pod template : le Deployment crée des Pods, mais le Service ne les trouve pas, résultat `pod non trouvé` côté DNS.
- `kubectl delete deployment` ne supprime pas les objets globaux associés (ClusterRole, PV) : les lier explicitement ou les supprimer séparément.
- Les Secrets sont encodés, pas chiffrés par défaut : base64 se décode avec `kubectl get secret <s> -o jsonpath='{.data.key}' | base64 -d`.
- Créer deux objets de même type et même nom dans le même namespace échoue ; le nom est unique par namespace et type.

## Références

- https://kubernetes.io/docs/concepts/overview/working-with-objects/
- https://kubernetes.io/docs/concepts/overview/working-with-objects/labels/
- https://kubernetes.io/docs/concepts/architecture/garbage-collection/
