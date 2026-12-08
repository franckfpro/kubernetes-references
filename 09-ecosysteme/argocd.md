# ArgoCD

## Contexte

ArgoCD est un moteur GitOps : il observe un dépôt Git et applique l'état déclaré dans le cluster, en continu. Le Git devient la source de vérité, le cluster converge vers lui. Toute modification manuelle est détectée (drift) puis corrigée si `selfHeal` est activé. L'objet central est l'Application : un pointeur vers un dépôt (Helm chart, kustomize, YAML brut) et une destination (cluster, namespace).

## Architecture

```text
┌──────────────┐   dépôt Git (manifests, charts, overlays)
│  Repo server │   génère les manifests (helm template, kustomize build)
└──────┬───────┘
       │
┌──────▼───────────┐
│ App controller   │   compare l'état Git à l'état du cluster (diff)
└──────┬───────────┘
       │ sync (kubectl apply équivalent)
       ▼
   Cluster(s) cible(s)
```

Composants : API server (UI et CLI), repo-server (génération des manifests), application controller (diff et sync), redis, dex (SSO optionnel). L'application controller écrit dans les clusters cibles, pas dans Git : les PR font l'autorisation, ArgoCD applique.

## Première application

```bash
# Installation
kubectl create namespace argocd
kubectl apply -n argocd -f https://raw.githubusercontent.com/argoproj/argo-cd/stable/manifests/install.yaml

# CLI
curl -sSL -o argocd https://github.com/argoproj/argo-cd/releases/latest/download/argocd-linux-amd64
chmod +x argocd && sudo mv argocd /usr/local/bin/

# Login (port-forward puis mot de passe initial)
kubectl port-forward svc/argocd-server -n argocd 8080:443
argocd admin initial-password -n argocd
argocd login localhost:8080
```

```bash
# Créer une application depuis la CLI
argocd app create monapp \
  --repo https://git.example.com/infra/monapp.git \
  --path overlays/production \
  --dest-server https://kubernetes.default.svc \
  --dest-namespace production \
  --sync-policy automated

argocd app get monapp
argocd app sync monapp
```

Équivalent en manifest (la forme à privilégier, versionnée dans Git) :

```yaml
apiVersion: argoproj.io/v1alpha1
kind: Application
metadata:
  name: monapp
  namespace: argocd
  finalizers:
    - resources-finalizer.argocd.argoproj.io   # supprime aussi les ressources du cluster
spec:
  project: default
  source:
    repoURL: https://git.example.com/infra/monapp.git
    targetRevision: main
    path: overlays/production
  destination:
    server: https://kubernetes.default.svc
    namespace: production
  syncPolicy:
    automated:
      prune: true        # supprime les ressources qui ne sont plus dans Git
      selfHeal: true     # réapplique si quelqu'un a modifié le cluster à la main
    syncOptions:
      - CreateNamespace=true
      - ServerSideApply=true
    retry:
      limit: 5
      backoff:
        duration: 5s
        factor: 2
```

## SyncPolicy : les choix structurants

- `automated` : sync automatique dès que Git change. Sans lui, chaque déploiement demande un clic ou un `argocd app sync`.
- `prune: true` : une ressource retirée de Git est supprimée du cluster. Puissant et dangereux : supprimer un fichier par accident supprime l'objet en prod. Protéger avec des AppProjects et des revues de PR.
- `selfHeal: true` : toute divergence (kubectl edit, helm upgrade manuel) est corrigée. À activer pour la vraie discipline GitOps.
- `ServerSideApply` : évite les conflits sur les champs non gérés par ArgoCD (labels ajoutés par des contrôleurs).
- `CreateNamespace=true` : crée le namespace destination si absent.

## AppProjects : gouvernance

Un AppProject restreint ce que les Applications d'un groupe peuvent déployer :

```yaml
apiVersion: argoproj.io/v1alpha1
kind: AppProject
metadata:
  name: production
  namespace: argocd
spec:
  sourceRepos:
    - https://git.example.com/infra/*
  destinations:
    - server: https://kubernetes.default.svc
      namespace: production
  clusterResourceWhitelist: []       # interdit les ressources cluster-scoped
  roles:
    - name: deployer
      policies:
        - p, proj:production:deployer, applications, sync, production/*, allow
```

Un projet par équipe ou par environnement : sans lui, une Application malveillante ou maladroite peut déployer n'importe où.

## App-of-apps : gérer les applications par Git

Pattern structurant : une Application racine pointe vers un dossier d'Applications, chacune gérant un service.

```text
gitops/
└── apps/
    ├── kustomization.yaml
    ├── monapp.yaml          # Application monapp
    ├── postgres.yaml        # Application postgres
    └── monitoring.yaml      # Application monitoring
```

```yaml
apiVersion: argoproj.io/v1alpha1
kind: Application
metadata:
  name: apps-root
  namespace: argocd
spec:
  project: default
  source:
    repoURL: https://git.example.com/infra/gitops.git
    targetRevision: main
    path: apps
  destination:
    server: https://kubernetes.default.svc
    namespace: argocd
  syncPolicy:
    automated:
      selfHeal: true
```

Ajouter un service au cluster devient une PR qui ajoute un fichier YAML : rien à faire côté ArgoCD.

## Sync waves et hooks

Les resources d'une application peuvent être ordonnées par annotation :

```yaml
metadata:
  annotations:
    argocd.argoproj.io/sync-wave: "0"   # wave -1, 0, 1, 2... dans l'ordre
    argocd.argoproj.io/hook: PreSync    # PreSync, Sync, PostSync, Skip
    argocd.argoproj.io/hook-delete-policy: HookSucceeded
```

Typique : Job de migration en `PreSync` (wave -1), déploiement en wave 0, vérification en `PostSync`. Une wave attend que la précédente soit saine.

## Multi-cluster

ArgoCD tourne dans un cluster d'administration et pilote les clusters cibles :

```bash
# Enregistrer un cluster cible
argocd cluster add kind-dev --name dev

# L'Application pointe alors vers ce cluster
spec:
  destination:
    name: dev
    namespace: production
```

Les credentials des clusters cibles sont stockés dans le Secret du namespace argocd : leur gestion fait partie du durcissement du cluster ArgoCD.

## Commandes utiles

```bash
argocd app list
argocd app get monapp
argocd app diff monapp                 # ce qui va changer au prochain sync
argocd app sync monapp
argocd app sync monapp --async          # ne pas attendre
argocd app history monapp
argocd app rollback monapp <id>         # revient à une révision Git précédente
argocd app delete monapp

# Déboguer la génération des manifests
argocd app manifests monapp | less      # le rendu réel (helm/kustomize) que ArgoCD applique

# Actions manuelles ponctuelles
argocd app actions run monapp restart --kind deployment

# Santé globale
argocd admin apps list --all-namespaces
kubectl get applications -n argocd
```

## Santé et drift

Statuts d'une Application : `Synced` / `OutOfSync` (l'état du cluster diffère de Git), et `Healthy` / `Degraded` / `Progressing` (l'état opérationnel). Les deux axes sont indépendants : une application peut être Synced mais Degraded (crash), ou OutOfSync mais Healthy (quelqu'un a patché à la main, selfHeal va le corriger).

```bash
kubectl get applications -n argocd \
  -o custom-columns='NAME:.metadata.name,SYNC:.status.sync.status,HEALTH:.status.health.status,REVISION:.status.sync.revision'
```

## Pièges courants

- `prune: true` sans gouvernance : une PR qui supprime un dossier supprime les ressources en prod. Exiger une revue, et prévoir un AppProject qui limite les namespaces.
- Divergences non détectées : sans `selfHeal`, kubectl apply manuel crée un drift invisible tant que personne ne regarde. Activer selfHeal dès que possible.
- Secrets dans Git en clair : même dans le dépôt GitOps. Utiliser SealedSecrets, SOPS (via ArgoCD), ou External Secrets Operator.
- Un Application manifest qui se référence lui-même (source et destination dans le namespace argocd) : boucle de sync. L'app-of-apps doit pointer vers des Applications qui ne gèrent pas elle-même.
- Les hooks PostSync attendent une ressource saine : un hook mal écrit bloque toutes les applications de la wave suivante. Tester les hooks sur un environnement isolé.
- Changements non détectés car hors du périmètre ArgoCD : des labels ajoutés par des contrôleurs (istio, linkerd) ne sont pas dans Git, mais font apparaître l'app en OutOfSync. IgnoredDifferences ou ServerSideApply règlent le cas courant.
- Le repo-server met les manifests en cache : après un changement de chart tiers, forcer le refresh (`argocd app sync --force-refresh` ou `hard refresh` dans l'UI) avant de conclure à un bug.
- ArgoCD ne fait pas de rollback automatique en cas d'échec : contrairement à Helm, l'Application reste en erreur jusqu'à une correction dans Git. Prévoir la revue des applications Degraded dans le monitoring.
- Permissions : les Applications créées par les équipes ont besoin d'un AppProject restrictif, sinon elles peuvent cibler n'importe quel namespace du cluster.

## Références

- https://argo-cd.readthedocs.io/en/stable/
- https://argo-cd.readthedocs.io/en/stable/user-guide/application_sources/
- https://argo-cd.readthedocs.io/en/stable/operator-manual/declarative-setup/
