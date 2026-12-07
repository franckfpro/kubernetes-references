# Arborescence recommandée

```text
gitops-infrastructure/
├── .github/
│   └── workflows/
│       └── validate.yaml          # CI : validation des manifestes (kubeconform, kustomize)
├── bootstrap/
│   ├── argocd/                    # Installation et configuration initiale d'ArgoCD
│   └── root-app.yaml              # Manifeste racine déployant l'ensemble des applications
├── infrastructure/                # Composants techniques transverses du cluster
│   ├── cert-manager/
│   │   ├── base/
│   │   └── overlays/
│   │       ├── staging/
│   │       └── production/
│   ├── ingress-nginx/
│   └── monitoring/                # Stack Prometheus / Grafana
├── apps/                          # Applications métiers ou microservices
│   └── web-api/
│       ├── base/                  # Manifestes génériques (Deployment, Service)
│       │   ├── deployment.yaml
│       │   ├── kustomization.yaml
│       │   └── service.yaml
│       └── overlays/              # Surcharges par environnement (replicas, tags d'images, ingress)
│           ├── staging/
│           │   ├── kustomization.yaml
│           │   └── patch-replicas.yaml
│           └── production/
│               ├── kustomization.yaml
│               └── patch-resources.yaml
├── docs/
│   └── architecture.png           # Schéma d'architecture du cluster et du flux GitOps
└── README.md
```

### Principes clés de cette architecture

* **Dossier `bootstrap/` :** Contient uniquement ce qui est nécessaire pour amorcer le moteur GitOps sur un cluster vierge.
* **Séparation `infrastructure/` et `apps/` :** Isole les briques systèmes critiques (réseau, sécurité, observabilité) des charges de travail applicatives.
* **Pattern `base/` et `overlays/` (Kustomize) :** Évite la duplication de code YAML. Les paramètres communs restent dans `base/`, tandis que les différences entre `staging` et `production` (nombre de réplicas, limites CPU/RAM, noms de domaine) sont gérées par des patchs dans `overlays/`.
* **Pipeline CI (`.github/workflows/`) :** Garantit qu'aucune erreur de syntaxe ou faille de sécurité évidente n'est fusionnée sur la branche principale.

---
