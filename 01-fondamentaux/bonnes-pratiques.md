# Fiche de bonnes pratiques Kubernetes

Cette fiche rassemble les standards essentiels pour concevoir, déployer et opérer des applications robustes, sécurisées et maintenables sur un cluster Kubernetes.

## 1. Gestion des ressources et dimensionnement

* **Définition systématique des Requests et Limits** : Chaque conteneur doit spécifier des `resources.requests` (pour la planification) et des `resources.limits` (pour éviter la saturation des nœuds).
* **Qualité de service (QoS)** : Alignez les `requests` et les `limits` sur les mêmes valeurs pour les applications critiques afin d'obtenir une classe de QoS *Guaranteed*.
* **Éviter le OOMKilled** : Testez la consommation réelle en charge avant de fixer vos limites mémoire pour éviter des arrêts intempestifs.

```yaml
resources:
  requests:
    cpu: 100m
    memory: 128Mi
  limits:
    cpu: 500m
    memory: 512Mi

```

## 2. Résilience et haute disponibilité

* **Sondes de santé (Probes)** : Configurez toujours les trois types de sondes selon les besoins du service :
* `startupProbe` : Pour les applications lentes au démarrage.
* `livenessProbe` : Pour détecter les blocages internes et redémarrer le pod.
* `readinessProbe` : Pour s'assurer que le trafic n'arrive que lorsque le pod est prêt.


* **Stratégie de mise à jour** : Utilisez `RollingUpdate` avec des valeurs de `maxSurge` et `maxUnavailable` adaptées pour garantir zéro interruption de service lors des déploiements.
* **Redondance** : Ne déployez jamais un workload critique avec un seul réplica (`replicas: 2` minimum).

## 3. Sécurité et cloisonnement

* **Principe du moindre privilège** : Interdisez l'exécution des conteneurs en tant qu'utilisateur `root` via le `securityContext`.
* **Isolation des namespaces** : Séparez les environnements (dev, staging, production) et les équipes par des namespaces dédiés.
* **Network Policies** : Restreignez les flux réseau inter-pods par défaut en appliquant une politique de refus global, puis en autorisant uniquement les flux nécessaires.
* **Gestion des secrets** : Ne stockez jamais de données sensibles en clair dans les manifests Git. Utilisez des outils de gestion de secrets dédiés (External Secrets, Vault, SOPS).

```yaml
securityContext:
  runAsNonRoot: true
  runAsUser: 10001
  allowPrivilegeEscalation: false
  readOnlyRootFilesystem: true
  capabilities:
    drop:
      - ALL

```

## 4. Observabilité et traçabilité

* **Standardisation des labels** : Appliquez les labels recommandés par Kubernetes sur tous vos objets (`app.kubernetes.io/name`, `app.kubernetes.io/instance`, `app.kubernetes.io/version`, `app.kubernetes.io/part-of`).
* **Logs structurés** : Émettez les logs au format JSON sur la sortie standard (`stdout` / `stderr`) pour faciliter leur collecte par les agents de supervision.
* **Métriques applicatives** : Exposez un endpoint `/metrics` compatible Prometheus pour le suivi des performances métier et techniques.

## 5. Organisation du code et GitOps

* **Infrastructure as Code** : Versionnez l'intégralité des manifests dans Git.
* **Séparation des outils de templating** : Utilisez Kustomize pour la gestion des environnements ou Helm pour les composants packagés réutilisables, sans dupliquer le code brut.
* **Validation syntaxique** : Intégrez des outils de linter et de validation (`kubeconform`, `trivy`, `yamllint`) dans vos pipelines CI/CD avant l'application sur le cluster.

---
