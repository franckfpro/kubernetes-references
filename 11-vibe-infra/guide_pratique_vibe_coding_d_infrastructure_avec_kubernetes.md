# Fiche Pratique : Vibe Coding d'Infrastructure avec Kubernetes

Le **Vibe Coding** (popularisé par Andrej Karpathy) consiste à développer en guidant une IA par l'intention, le langage naturel et l'itération rapide plutôt que par l'écriture manuelle de chaque ligne de code. Appliqué à **Kubernetes (K8s)** et à l'Infrastructure as Code (IaC), cela permet de concevoir, déployer et déboguer des architectures complexes à une vitesse fulgurante, à condition d'encadrer strictement l'IA.

---

## 1. La Stack d'Outils Recommandée

Pour faire du Vibe Coding efficace sur Kubernetes, il faut connecter l'IA à votre contexte local (vos manifestes, vos charts Helm, et l'état réel de votre cluster).

* **Éditeurs & Agents IA :**
  * **Cursor / Windsurf :** Idéaux pour générer des dossiers entiers de manifestes YAML, des charts Helm ou du Terraform/OpenTofu avec une vision globale du dépôt (`@Codebase`).
  * **Claude Code / Aider :** Agents en ligne de commande (CLI) capables d'exécuter directement `kubectl`, lire les erreurs et corriger les fichiers YAML en boucle.
* **Outils CLI orientés IA pour Kubernetes :**
  * **`kubectl-ai` :** Plugin permettant de traduire des intentions en commandes ou manifestes (`kubectl ai "déploie 3 réplicas de nginx avec un service LoadBalancer"`).
  * **`k8sgpt` :** Outil de diagnostic qui analyse les erreurs du cluster (CrashLoopBackOff, Pending, etc.) et les explique en langage naturel avec des propositions de correctifs.
* **Environnement de test local (Bac à sable obligatoire) :**
  * **Kind (Kubernetes in Docker)** ou **Minikube** ou **k3d** : Ne faites *jamais* de vibe coding directement sur un cluster de production ou de staging partagé.

---

## 2. Le Workflow en 4 Étapes

### Étape 1 : Définir le contexte (Le fichier `.cursorrules` ou `CLAUDE.md`)
Avant de prompter, créez un fichier de règles à la racine de votre projet pour imposer vos standards à l'IA :
* Version cible de Kubernetes (ex: `v1.31`).
* Outils utilisés (ex: *Kustomize*, *Helm*, *ArgoCD*, *Cilium*).
* Contraintes de sécurité par défaut (ex: *toujours définir `resources.limits`*, *interdire `privileged: true`*, *utiliser des images distroless*).

### Étape 2 : Générer l'architecture par intention
Commencez par une vue macro avant de descendre dans les détails.
> **Prompt exemple :**
> *"Crée la structure d'un déploiement Kubernetes avec Kustomize (base + overlays dev et prod) pour une API Node.js stateless connectée à une base PostgreSQL externe. Inclus un HorizontalPodAutoscaler, un Ingress avec cert-manager, et un NetworkPolicy qui restreint le trafic entrant uniquement depuis l'Ingress Controller."*

### Étape 3 : Itérer et Déboguer en boucle fermée
Appliquez la configuration sur votre cluster local (`kind`) et laissez l'agent analyser les logs.
> **Prompt exemple :**
> *"Le pod `api-backend` est en `CrashLoopBackOff`. Exécute `kubectl describe pod` et `kubectl logs`, identifie la cause racine (probablement un problème de variables d'environnement ou de sonde Liveness) et modifie le fichier `deployment.yaml` pour corriger le problème."*

### Étape 4 : Durcir et Auditer (Hardening)
Une fois que "ça marche" (le *vibe* est bon), demandez à l'IA de passer en mode auditeur de sécurité avant de commiter.
> **Prompt exemple :**
> *"Agis comme un expert DevSecOps. Audite tous les manifestes YAML de ce dossier. Ajoute un `securityContext` strict (non-root, readOnlyRootFilesystem), vérifie les probes de santé et signale toute mauvaise pratique."*

---

## 3. Les Garde-Fous Indispensables (Anti-Hallucinations)

Le Vibe Coding sur de l'infrastructure comporte des risques majeurs (failles de sécurité, explosion des coûts cloud, perte de données). Appliquez ces règles d'or :

1. **Validation statique systématique :** Passez toujours les fichiers générés dans un linter avant déploiement :
   * `kubeconform` : Vérifie que le YAML respecte le schéma officiel de votre version K8s (évite les API dépréciées inventées par l'IA).
   * `trivy config .` ou `checkov` : Détecte instantanément les failles de sécurité dans les manifestes.
2. **Dry-Run avant Apply :** Utilisez systématiquement `kubectl apply --dry-run=server -f .` et `kubectl diff -f .` pour voir ce qui va réellement changer.
3. **Gestion des Secrets :** Interdisez à l'IA d'écrire des secrets en clair dans les fichiers YAML. Imposez l'utilisation d'**External Secrets Operator**, **Sealed Secrets** ou **SOPS**.
4. **GitOps comme filet de sécurité :** Ne laissez pas l'IA déployer en prod via CLI. L'IA modifie le dépôt Git, ouvre une Pull Request, et **ArgoCD** ou **Flux** synchronise le cluster après revue humaine.

---

## 4. Bibliothèque de Prompts Prêts à l'Emploi

### Sécurisation (RBAC & Network)
```text
Génère un Role et un RoleBinding Kubernetes minimalistes (principe du moindre privilège) permettant uniquement à un ServiceAccount nommé 'backup-agent' de lister et lire les Pods et les PersistentVolumeClaims dans le namespace 'data'.
```

### Scalabilité & Résilience
```text
Ajoute une configuration de haute disponibilité à ce Deployment : configure un PodDisruptionBudget (minAvailable: 2), des règles de podAntiAffinity pour répartir les pods sur différents nœuds (topologyKey: kubernetes.io/hostname), et ajuste les probes startup/liveness/readiness pour une application Java lente au démarrage.
```

### Diagnostic d'incident
```text
Voici la sortie de `kubectl get events --sort-by='.lastTimestamp'`. Explique chronologiquement ce qui s'est passé lors du dernier déploiement, pourquoi le trafic a été interrompu pendant 15 secondes, et propose la configuration exacte de `terminationGracePeriodSeconds` et `preStop` hook pour obtenir un Zero-Downtime Deployment.
```

---

## 5. Checklist avant de pousser en Production

- [ ] Les versions d'images Docker sont figées avec un tag précis ou un digest SHA256 (pas de `:latest`).
- [ ] Les `requests` et `limits` CPU/Mémoire sont définis sur chaque conteneur.
- [ ] Les manifestes passent `kubeconform` et `trivy config` sans erreur critique.
- [ ] Aucun secret ou mot de passe n'est présent en clair dans le code généré.
- [ ] Le déploiement a été testé de bout en bout sur un cluster éphémère (`kind`).
