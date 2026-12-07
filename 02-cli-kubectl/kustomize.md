# Kustomize

## Contexte

Kustomize est l'outil de personnalisation de manifests intégré à kubectl. Contrairement à Helm, il n'utilise pas de templates : il part de manifests YAML valides (le base) et leur applique des transformations déclaratives (overlays) pour chaque environnement. Principe : aucune variable, que du YAML déjà déployable.

## Concepts

### Structure base et overlays

```text
├── base/
│   ├── kustomization.yaml
│   ├── deployment.yaml
│   ├── service.yaml
│   └── configmap.yaml
├── overlays/
│   ├── dev/
│   │   └── kustomization.yaml
│   ├── staging/
│   │   └── kustomization.yaml
│   └── prod/
│       ├── kustomization.yaml
│       ├── replica-count.yaml      # patch
│       └── resources-limits.yaml   # patch
```

```yaml
# base/kustomization.yaml
apiVersion: kustomize.config.k8s.io/v1beta1
kind: Kustomization

resources:
  - deployment.yaml
  - service.yaml
  - configmap.yaml

commonLabels:
  app.kubernetes.io/part-of: mon-app

images:
  - name: registry.example.com/mon-app
    newTag: 1.4.2
```

```yaml
# overlays/prod/kustomization.yaml
apiVersion: kustomize.config.k8s.io/v1beta1
kind: Kustomization

namespace: production
namePrefix: prod-
nameSuffix: -v2

resources:
  - ../../base

patches:
  - path: replica-count.yaml
    target:
      kind: Deployment
      name: mon-app
  - path: resources-limits.yaml

replicas:
  - name: mon-app
    count: 5

configMapGenerator:
  - name: app-config
    behavior: merge
    literals:
      - LOG_LEVEL=warn
```

### Les deux types de patch

```yaml
# 1. Patch stratégique (recommandé) : fusion JSON6902, cible précise
# overlays/prod/replica-count.yaml
apiVersion: apps/v1
kind: Deployment
metadata:
  name: mon-app
spec:
  replicas: 5
```

```yaml
# 2. Patch JSON6902 : pour les listes et les chemins exacts
patches:
  - target:
      kind: Deployment
      name: mon-app
    patch: |-
      - op: replace
        path: /spec/template/spec/containers/0/image
        value: registry.example.com/mon-app:2.0.0
      - op: add
        path: /spec/template/spec/containers/0/env/-
        value:
          name: TZ
          value: Europe/Paris
```

Remarque : avec les versions récentes de kustomize, le patch stratégique gère aussi les listes via `components` et cibles par label. Préférer toujours le patch stratégique quand c'est possible, réserver JSON6902 aux insertions dans les listes.

## Commandes essentielles

```bash
# Rendre les manifests finaux sans les appliquer : réflexe de revue
kubectl kustomize overlays/prod
# ou avec la CLI dédiée (plus à jour que le binaire kubectl)
kustomize build overlays/prod

# Appliquer un overlay
kubectl apply -k overlays/dev
kubectl apply -k overlays/prod

# Diff avant application
kubectl diff -k overlays/prod

# Supprimer tout ce que gère un overlay
kubectl delete -k overlays/prod

# Éditer sans éditeur
kubectl patch --local -k overlays/prod ...
```

## Générateurs

Les generators créent des ConfigMaps et Secrets à partir de fichiers ou de littéraux, avec un suffixe de hash : toute modification du contenu change le nom de la ressource, ce qui déclenche un rolling update automatique des Pods.

```yaml
configMapGenerator:
  - name: app-config
    files:
      - config/app.properties
    literals:
      - LOG_LEVEL=info

secretGenerator:
  - name: db-pass
    literals:
      - password=s3cr3t
```

```yaml
# Le Deployment référence le nom sans le hash : kustomize réécrit la référence
envFrom:
  - configMapRef:
      name: app-config
```

```bash
# Vérifier le rendu du hash
kubectl kustomize base | grep -A1 'name: app-config'
```

Pour désactiver le hash et écraser une ressource existante :

```yaml
generatorOptions:
  disableNameSuffixHash: true   # à réserver aux cas particuliers, le hash est le comportement voulu
```

## Components

Les `components` sont des blocs de kustomization réutilisables entre plusieurs overlays, utiles pour factoriser une caractéristique (monitoring, ingress) sans dupliquer la config :

```yaml
# components/monitoring/kustomization.yaml
apiVersion: kustomize.config.k8s.io/v1alpha1
kind: Component

patches:
  - path: pod-monitor.yaml

commonLabels:
  monitoring: enabled
```

```yaml
# overlays/prod/kustomization.yaml
components:
  - ../../components/monitoring
```

## Comparison avec Helm

| Critère | Kustomize | Helm |
|---|---|---|
| Modèle | Patches sur du YAML final | Templates Go paramétrés |
| apprentissage | YAML pur | Go templating |
| Gestion des révisions | Rien en cluster (via GitOps ou apply) | Releases versionnées dans le cluster |
| Rollback natif | Non (à confier à ArgoCD/Flux) | `helm rollback` |
| Dépendances | Components, sous-charts via resources | Dépendances de charts |

Choix courant en pratique : kustomize pour des manifests simples et du GitOps, Helm pour consommer des charts tiers.

## Pièges courants

- `commonLabels` est déprécié au profit de `labels` avec `includeSelectors: false` ou `includeTemplates: true` : les labels ajoutés aux selectors après coup cassent les Services et Deployments existants.
- Oublier d'inclure les fichiers de patch dans `resources` ou `patches` : le patch est silencieusement ignoré, vérifier le rendu avec `kustomize build`.
- Le `target` d'un patch doit matcher exactement le nom APRÈS application des préfixes et suffixes : l'ordre de résolution des noms est `namePrefix` appliqué après le matching, utiliser le nom d'origine dans le target.
- Modifier un manifest du base dans un overlay sans patch : impossible, le base est figé. Si la divergence devient majeure, déplacer la ressource dans l'overlay.
- Les générateurs renomment les ConfigMaps à chaque changement : toute ressource qui référence le ConfigMap doit le faire par le nom de base (référence réécrite par kustomize), sinon le Pod garde l'ancienne version.
- `kubectl apply -k` avec un `namespace:` dans l'overlay ne crée pas le namespace : l'ajouter explicitement dans `resources` ou le créer au préalable.

## Références

- https://kubectl.docs.kubernetes.io/guides/introduction/kustomize/
- https://github.com/kubernetes-sigs/kustomize
- https://kubernetes.io/docs/tasks/manage-kubernetes-objects/kustomization/
