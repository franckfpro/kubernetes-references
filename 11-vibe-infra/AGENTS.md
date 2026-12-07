# AGENTS.md

## Contexte du dépôt
- Dossier d'infra-as-code Kubernetes (actuellement minimal : pas de manifests/charts détectés, seulement `guide_pratique_vibe_coding_d_infrastructure_avec_kubernetes.md`).
- Avant toute modification, lire les fichiers existants pour conserver le contexte et les conventions déjà posées.
- Aucune CI, commande de build/test, ni config d'outillage (Kustomize/Helm/ArgoCD/etc.) n'est versionnée pour l'instant ; ne pas inventer de workflow. Si un outillage est ajouté, s'y conformer.

## Règles pour les manifests Kubernetes
Appliquer ces pratiques par défaut lors de la création/modification de ressources :

- **Ressources/QoS** : définir `resources.requests` et `resources.limits` sur chaque conteneur. Pour les workloads critiques, aligner requests/limits (QoS `Guaranteed`) et dimensionner la mémoire selon la charge réelle (éviter OOMKilled).
- **Résilience** : configurer les probes pertinentes (`startupProbe`/`livenessProbe`/`readinessProbe`), utiliser une stratégie de mise à jour sans interruption (`RollingUpdate` + `maxSurge`/`maxUnavailable` adaptés), et éviter les workloads critiques à un seul réplica (>= 2).
- **Sécurité** : exécuter en non-root avec `securityContext` strict (`runAsNonRoot`, `runAsUser` non-root, `allowPrivilegeEscalation: false`, `readOnlyRootFilesystem: true` quand possible, `capabilities.drop: ["ALL"]`). Appliquer le moindre privilège, isoler par namespace, et prévoir des NetworkPolicies restrictives.
- **Secrets/config** : ne jamais committer de secrets en clair dans les manifests Git. Prévoir External Secrets / Vault / SOPS (ou équivalent déjà adopté par le repo).
- **Images** : ne pas utiliser `:latest` ; figer une version/tag précis ou un digest SHA256.
- **Observabilité/labels** : ajouter les labels recommandés (`app.kubernetes.io/name`, `instance`, `version`, `part-of`) et privilégier des logs JSON sur stdout/stderr ; exposer `/metrics` si l'app le permet.

## Validation avant proposition/commit
- Valider la syntaxe/schéma des manifests avec les outils disponibles dans l'environnement (ex. `kubeconform`, `yamllint`).
- Scanner la sécurité des configs IaC quand possible (ex. `trivy config .`).
- Pour un changement applicable à un cluster, préférer un flux sûr : `kubectl diff -f <path>` puis `kubectl apply --dry-run=server -f <path>` avant `apply` réel. Ne pas déployer en prod via CLI sans processus GitOps/revue si le repo en définit un.

## Style de contribution dans ce repo
- Garder les changements petits, explicites et cohérents avec la structure existante (Kustomize/Helm/autre) une fois présente.
- Ne pas ajouter de dépendances/outils/processus non demandés ; documenter uniquement ce qui est vérifiable dans le dépôt.
