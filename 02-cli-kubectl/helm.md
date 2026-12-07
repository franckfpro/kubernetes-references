# Helm

## Contexte

Helm est le gestionnaire de paquets de Kubernetes. Un chart regroupe des manifests YAML paramétrables : les valeurs par défaut dans `values.yaml`, les variables dans les templates Go. Helm gère un cycle de vie complet par release : installation, mise à jour, rollback, désinstallation, avec versionnement de chaque release dans le cluster.

## Concepts

### Vocabulaire

- Chart : paquet contenant les templates et les valeurs par défaut.
- Release : instance d'un chart installée dans un cluster. Le même chart peut être installé plusieurs fois avec des noms de release différents.
- Values : paramètres du chart, surchargés par couche (défauts du chart, fichier `-f`, options `--set`).
- Repository : dépôt d'charts, avec un `index.yaml`. Les registres OCI (ghcr.io, docker.io) sont aussi supportés depuis Helm 3.8 de façon stable.

### Structure d'un chart

```text
mon-chart/
├── Chart.yaml          # métadonnées : name, version (du chart), appVersion (de l'app)
├── values.yaml         # valeurs par défaut
├── values.schema.json  # validation optionnelle des values
├── templates/
│   ├── deployment.yaml
│   ├── service.yaml
│   ├── _helpers.tpl    # helpers réutilisables (labels, noms)
│   └── NOTES.txt       # affiché après l'installation
└── charts/             # sous-charts (dépendances)
```

Exemple de template et de surcharge :

```yaml
# templates/deployment.yaml
apiVersion: apps/v1
kind: Deployment
metadata:
  name: {{ include "mon-chart.fullname" . }}
  labels:
    {{- include "mon-chart.labels" . | nindent 4 }}
spec:
  replicas: {{ .Values.replicaCount }}
  template:
    spec:
      containers:
        - name: {{ .Chart.Name }}
          image: "{{ .Values.image.repository }}:{{ .Values.image.tag | default .Chart.AppVersion }}"
```

```bash
# Priorité croissante des values : défauts du chart < -f < --set
helm install web ./mon-chart -f values-prod.yaml --set image.tag=1.28
```

## Commandes essentielles

### Dépôts

```bash
helm repo add bitnami https://charts.bitnami.com/bitnami
helm repo list
helm repo update                          # équivalent d'un apt update
helm search repo nginx
helm search hub postgres                  # recherche sur artifacthub.io
```

### Installation et mise à jour

```bash
helm install web ./mon-chart              # depuis un dossier local
helm install web bitnami/nginx            # depuis un dépôt
helm install web bitnami/nginx --version 15.4.0   # version précise, jamais à blanc en prod

# Aplatir les templates sans installer : première étape de toute revue
helm template web ./mon-chart -f values-prod.yaml | less

# Installer avec création du namespace
helm install web ./mon-chart -n production --create-namespace

# Mise à jour (le drapeau install évite le distinguo install/upgrade)
helm upgrade --install web ./mon-chart -f values-prod.yaml

# Surveiller le résultat d'un upgrade en attente
helm status web
kubectl rollout status deploy/web-web
```

### Releases

```bash
helm list -A
helm list -n production
helm history web                          # révisions avec statut et description
helm get values web                       # valeurs réellement appliquées
helm get manifest web                     # manifests générés par la release
helm get all web
```

### Rollback et suppression

```bash
helm rollback web 3                       # retour à la révision 3 (crée une nouvelle révision)
helm rollback web                         # révision précédente
helm uninstall web -n production
helm uninstall web --keep-history         # conserve l'historique pour audit
```

### Dépendances et packaging

```bash
# Déclarer dans Chart.yaml
# dependencies:
#   - name: postgresql
#     version: "15.x.x"
#     repository: https://charts.bitnami.com/bitnami
#     condition: postgresql.enabled
helm dependency update ./mon-chart        # télécharge dans charts/
helm package ./mon-chart                  # produit mon-chart-1.0.0.tgz
helm lint ./mon-chart                     # validation du chart
helm show values bitnami/postgresql      # lire les values d'un chart avant install
helm show chart bitnami/postgresql
```

## Écriture de charts : bonnes pratiques

- Toujours préfixer les noms avec un helper fullname incluant la release : plusieurs releases du même chart doivent cohabiter.
- Mettre les valeurs variables dans `values.yaml` et ne rien coder en dur dans les templates.
- Valider les entrées critiques avec `required` et `fail` dans les templates :

```yaml
{{- required "database.password est requis" .Values.database.password | b64enc | quote }}
```

- Rendre les labels conformes aux recommandations (`app.kubernetes.io/name`, `app.kubernetes.io/instance`) pour la compatibilité avec les outils.
- Utiliser `values.schema.json` pour rejeter les valeurs invalides dès l'installation.
- Éviter les fonctions coûteuses dans les templates (`randAlphaNum` dans un resource name casse les upgrades, la valeur change à chaque rendu).

## Hooks et tests

```yaml
# Un Job de migration exécuté avant le reste de l'upgrade
metadata:
  annotations:
    "helm.sh/hook": pre-upgrade,pre-install
    "helm.sh/hook-weight": "1"
    "helm.sh/hook-delete-policy": hook-succeeded
```

```bash
# Tests embarqués dans le chart (annotations: helm.sh/hook: test)
helm test web
```

## Cas d'usage fréquents

### Comparer avant d'appliquer

```bash
# Plugin recommandé : helm-diff
helm plugin install https://github.com/databus23/helm-diff
helm diff upgrade web ./mon-chart -f values-prod.yaml
```

### Registres OCI

```bash
helm registry login ghcr.io
helm pull oci://ghcr.io/mon-org/mon-chart --version 1.2.0
helm upgrade --install web oci://ghcr.io/mon-org/mon-chart --version 1.2.0
```

### Stockage des releases

Helm 3 stocke les releases dans des Secrets du namespace cible (`sh.helm.release.v1.<release>.v<révision>`). Conséquences : le rollback nécessite que ces Secrets survivent, et un namespace supprimé emporte l'historique de la release. Sur des clusters avec beaucoup de révisions, purger l'historique ancien évite de gonfler etcd.

```bash
# Nettoyer les révisions orphelines (plugin helm-mapkubeapis ou suppression manuelle)
kubectl get secrets -n production | grep sh.helm.release.v1
```

## Pièges courants

- `helm upgrade` ne fait pas de `kubectl apply` : les champs supprimés du template ne sont pas nettoyés automatiquement (Helm 3 à trois voies, mais imparfait sur les ressources détachées). Vérifier avec `helm get manifest`.
- Un upgrade en échec laisse la release en `pending-upgrade` : finir avec `helm rollback` ou relancer l'upgrade, jamais supprimer les Secrets de release à la main sauf impasse.
- `--set` ne gère pas bien les types et les listes imbriquées : préférer les fichiers `-f` versionnés.
- Les images taggées `latest` combinées à `imagePullPolicy: IfNotPresent` donnent des Pods à versions mixtes : toujours pinner l'image via `image.tag`.
- Ne jamais modifier un chart dans le répertoire de cache du dépôt : forker ou vendoring via `helm dependency update`.
- Différence entre la version du chart (Chart.yaml `version`) et l'`appVersion` : c'est la première qui pilote les révisions de la release.

## Références

- https://helm.sh/docs/intro/quickstart/
- https://helm.sh/docs/topics/charts/
- https://helm.sh/docs/howto/charts_tips_and_tricks/
- https://artifacthub.io/
