# Deployments et stratégies de mise à jour

## Contexte

Un Deployment gère l'évolution des Pods d'une application sans état : il crée des ReplicaSets pour chaque révision et orchestre la transition de l'ancienne version vers la nouvelle. Bien régler une stratégie de mise à jour évite les coupures de service, les déploiements "fantômes" qui n'avancent plus et les rollbacks à l'aveugle.

## Anatomie du Deployment

```yaml
apiVersion: apps/v1
kind: Deployment
metadata:
  name: mon-app
  annotations:
    kubernetes.io/change-cause: "v1.5.0 : image et limites CPU"
spec:
  replicas: 6
  revisionHistoryLimit: 10          # nombre d'anciens ReplicaSets conservés pour rollback
  minReadySeconds: 30               # un Pod doit rester Ready 30 s avant de compter
  progressDeadlineSeconds: 600      # au-delà : statut Progressing=False (échec de rollout)
  strategy:
    type: RollingUpdate
    rollingUpdate:
      maxSurge: 25%                 # Pods supplémentaires acceptés pendant le rollout
      maxUnavailable: 25%           # Pods indisponibles tolérés pendant le rollout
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
          image: registry.example.com/mon-app:1.5.0
          readinessProbe:           # indissociable d'un rollout fiable
            httpGet:
              path: /healthz
              port: 8080
            initialDelaySeconds: 5
            periodSeconds: 10
```

Rôles clés des champs :

- `minReadySeconds` : le seul frein réel au rollout. Sans lui, un Pod qui devient Ready puis crash 5 secondes plus tard a déjà permis d'en lancer d'autres. Le mettre à une valeur supérieure au temps de démarrage nominal.
- `progressDeadlineSeconds` : après ce délai sans progression, le Deployment passe en échec, ce qui déclenche les alertes ArgoCD/Flux. Défaut 600 s.
- `maxSurge` / `maxUnavailable` : en nombre ou en pourcentage. Pour les applications qui exigent une capacité constante : `maxSurge: 1`, `maxUnavailable: 0`.
- `revisionHistoryLimit` : 10 par défaut. Réduire pour alléger etcd, garder assez pour revenir en arrière.

## Stratégies natives

### RollingUpdate (défaut)

Remplacement progressif. Le contrôleur crée un nouveau ReplicaSet, monte ses réplicas, descend l'ancien, au rythme des deux bornes.

```yaml
strategy:
  type: RollingUpdate
  rollingUpdate:
    maxSurge: 1
    maxUnavailable: 0   # capacité toujours complète, un peu plus lent
```

### Recreate

Tous les Pods sont tués avant que les nouveaux démarrent : coupure totale, mais utile quand deux versions ne peuvent pas cohabiter (migration de schéma incompatible, port identique avec état local).

```yaml
strategy:
  type: Recreate
```

## Stratégies construites par-dessus

Kubernetes ne fournit pas blue-green ni canary nativement : ce sont des patterns de construction.

### Blue-green

Deux Deployments complets, un Service ou un Ingress bascule le trafic de l'un vers l'autre.

```yaml
# Deployments : mon-app-blue (v1) et mon-app-green (v2), le Service cible l'un des deux
kind: Service
spec:
  selector:
    app: mon-app
    version: blue      # bascule : changer blue en green
```

Avantages : rollback instantané (rebasculer le selector). Contraintes : double capacité pendant la bascule, migrations de base de données rétrocompatibles obligatoires. Outils qui l'automatisent : Argo Rollouts, Flagger.

### Canary

Un Deployment principal et un Deployment canary avec le même label de Service. Le trafic se répartit selon le nombre de réplicas, ou par pourcentage exact via Argo Rollouts, Flagger, ou un Ingress/Gateway capable de pondérer.

```yaml
# Service unique, deux Deployments :
# mon-app : replicas 9 (stable)
# mon-app-canary : replicas 1 (~10 % du trafic)
# Le canary reçoit le même readinessProbe, même labels de Service
```

Approche fine avec Argo Rollouts (extrait) :

```yaml
apiVersion: argoproj.io/v1alpha1
kind: Rollout
spec:
  strategy:
    canary:
      steps:
        - setWeight: 5
        - pause: { duration: 5m }
        - setWeight: 25
        - pause: { duration: 10m }
        - analysis:
            templates:
              - templateName: error-rate-check
```

## Commandes de pilotage

```bash
# Suivre et contrôler un rollout
kubectl rollout status deploy/mon-app --timeout=120s
kubectl rollout history deploy/mon-app
kubectl rollout restart deploy/mon-app          # rotation sans changement d'image
kubectl rollout undo deploy/mon-app
kubectl rollout undo deploy/mon-app --to-revision=3
kubectl rollout pause deploy/mon-app            # cumuler plusieurs changements
kubectl resume deploy/mon-app

# Mettre à jour l'image proprement
kubectl set image deploy/mon-app web=registry.example.com/mon-app:1.5.1

# Diagnostiquer un rollout bloqué
kubectl get rs                                  # un RS avec desired > ready
kubectl describe deploy mon-app                 # conditions Progressing, Available
kubectl get events --field-selector involvedObject.kind=Pod | tail -20
```

## Choreographie d'un rollout réussi

1. Une readinessProbe correcte : sans elle, un Pod qui écoute trop tôt reçoit du trafic et échoue ; l'ancienne version reste le filet.
2. `minReadySeconds` calé sur le temps de démarrage réel.
3. `maxUnavailable: 0` si la capacité doit rester constante.
4. `revisionHistoryLimit` suffisant pour revenir en arrière.
5. Annotation `change-cause` à chaque changement pour l'historique lisible.
6. Vérifier `kubectl rollout status` dans le pipeline de déploiement, pas seulement le code de retour de `kubectl apply`.

## Pièges courants

- `kubectl apply` retourne 0 même si le rollout échoue ensuite : dans une CI, toujours enchaîner sur `kubectl rollout status --timeout`.
- Un Deployment de 1 réplica avec `maxUnavailable: 25%` arrondit vers le bas à 0 Pod indisponible... sauf si `maxSurge` est aussi à 0 : le Pod est alors détruit avant recréation, coupure brève garantie. Ne jamais laisser les deux à 0.
- Modifier le template d'un Pod directement (`kubectl edit pod`) est écrasé par le Deployment : ne modifier que le Deployment.
- Le champ `spec.selector` d'un Deployment est immuable après création : le changer exige de supprimer et recréer le Deployment.
- `imagePullPolicy: Always` implicite quand le tag est `latest` : des Pods à versions mixtes après un simple redémarrage. Pinner les tags.
- Les configurations applicatives montées via ConfigMap ne déclenchent pas de rollout automatique : utiliser un hash de nom (générateurs kustomize) ou `kubectl rollout restart` explicitement.
- Un crash-loop au démarrage fait tourner le rollout en échec silencieux pendant 600 s : régler `progressDeadlineSeconds` et alerter sur la condition `Progressing=False`.

## Références

- https://kubernetes.io/docs/concepts/workloads/controllers/deployment/
- https://kubernetes.io/docs/concepts/workloads/controllers/deployment/#strategy
- https://argoproj.github.io/argo-rollouts/
