# API versions

## Contexte

Toutes les ressources Kubernetes sont manipulées via l'API REST du kube-apiserver. Chaque ressource est identifiée par un `apiVersion` et un `kind` dans son manifest. Comprendre les groupes d'API et les règles de versioning est indispensable pour écrire des manifests valides et anticiper les déprecations.

## Concepts

### Groupes d'API

Les ressources sont réparties en deux catégories :

- Le groupe historique dit "core", noté `v1` seul, qui contient les objets fondamentaux : Pod, Service, ConfigMap, Secret, PersistentVolume, PersistentVolumeClaim, Namespace, Node.
- Les groupes nommés, au format `GROUPE/VERSION`, introduits progressivement :

| Groupe | Version | Exemples de ressources |
|---|---|---|
| apps | v1 | Deployment, StatefulSet, DaemonSet, ReplicaSet |
| batch | v1 | Job, CronJob |
| networking.k8s.io | v1 | Ingress, NetworkPolicy |
| rbac.authorization.k8s.io | v1 | Role, RoleBinding, ClusterRole, ClusterRoleBinding |
| autoscaling | v2 | HorizontalPodAutoscaler |
| policy | v1 | PodDisruptionBudget |
| storage.k8s.io | v1 | StorageClass, VolumeAttachment |
| coordination.k8s.io | v1 | Lease |
| apiextensions.k8s.io | v1 | CustomResourceDefinition |

### Trois niveaux de stabilité des versions

- `alpha` : exemple `v1alpha1`. Désactivé par défaut, pas de garantie de rétrocompatibilité, à proscrire hors tests.
- `beta` : exemple `v1beta1`. Activé par défaut, rétrocompatibilité dans la limite du raisonnable. Les versions beta publiées avant Kubernetes 1.24 (type `v1beta1` historique) ne sont plus servies par les clusters récents.
- `GA` (general availability) : exemple `v1`. API stable et sous garantie de compatibilité.

Depuis Kubernetes 1.24, la politique officielle impose une seule beta maximale par API avant son passage en GA, et les betas sont souvent désactivées par défaut.

### Règles de déprecation

- Une version alpha peut être supprimée sans préavis entre deux releases.
- Une version stable ne peut pas être retirée avant une durée minimale : 12 mois après sa déprecation (12 mois ou 3 releases, le plus long des deux).
- Le passage d'une version à une autre se lit comme un cycle : `extensions/v1beta1` est devenu `apps/v1beta1`, puis `apps/v1beta2`, puis `apps/v1` (Deployment finalisé dans Kubernetes 1.9).

Champs concernés (exemples historiques à connaître) :

```yaml
# Deployments : ancien et nouveau apiVersion
apiVersion: extensions/v1beta1   # supprimé depuis Kubernetes 1.16
apiVersion: apps/v1              # version à utiliser
```

## Commandes utiles

### Lister les versions d'API servies par le cluster

```bash
kubectl api-versions
```

### Lister toutes les ressources avec leur groupe, version et kind

```bash
kubectl api-resources
kubectl api-resources --namespaced=true
kubectl api-resources --api-group=apps
```

### Voir les versions supportées par kubectl lui-même

```bash
kubectl version
```

### Explorer le schéma d'une ressource

```bash
kubectl explain deployment
kubectl explain deployment.spec.strategy
```

### Interroger l'API brute

```bash
kubectl get --raw /apis
kubectl get --raw /apis/apps/v1 | jq '.resources[].name'
```

## apiVersion : aide-mémoire

```yaml
# Objets core
apiVersion: v1
kind: Pod

# Groupes nommés
apiVersion: apps/v1                        # kind: Deployment, StatefulSet, DaemonSet
apiVersion: batch/v1                       # kind: Job, CronJob
apiVersion: networking.k8s.io/v1           # kind: Ingress, NetworkPolicy
apiVersion: rbac.authorization.k8s.io/v1   # kind: Role, ClusterRoleBinding
apiVersion: autoscaling/v2                 # kind: HorizontalPodAutoscaler
apiVersion: policy/v1                      # kind: PodDisruptionBudget
```

Vérifier la version réellement supportée par le cluster cible avant d'écrire un manifest :

```bash
kubectl api-versions | grep -E 'autoscaling|networking'
```

## Pièges courants

- `apps/v1` exige les sélecteurs explicites : depuis `apps/v1`, `spec.selector` est obligatoire dans un Deployment et ne peut plus être inféré.
- Un CronJob écrit en `batch/v1beta1` (Kubernetes < 1.21) doit être migré vers `batch/v1`, avec le champ `schedule` inchangé mais `startingDeadlineSeconds` au bon endroit.
- Les Ingress en `extensions/v1beta1` ou `networking.k8s.io/v1beta1` ne fonctionnent plus depuis Kubernetes 1.22 : passer à `networking.k8s.io/v1`, où `pathType` et le format de `backend` sont obligatoires.
- Les CRD installés (Prometheus Operator, cert-manager, ArgoCD) ajoutent leurs propres groupes d'API : `kubectl api-versions` les liste aussi.

## Références

- https://kubernetes.io/docs/reference/using-api/
- https://kubernetes.io/docs/reference/using-api/deprecation-guide/
- https://kubernetes.io/docs/tasks/extend-kubernetes/custom-resource/custom-resource-definitions/
