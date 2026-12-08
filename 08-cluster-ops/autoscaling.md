# Autoscaling

## Contexte

Trois mécanismes distincts, complémentaires : le HorizontalPodAutoscaler (HPA) ajuste le nombre de réplicas d'un Deployment, le VerticalPodAutoscaler (VPA) ajuste les requests et limits des Pods, le Cluster Autoscaler ajuste le nombre de nodes. Ils répondent à des questions différentes et se combinent avec précaution : HPA et VPA sur la même ressource CPU entrent en conflit.

## Vue d'ensemble

```text
HPA     : combien de Pods ?        (scale horizontal, sur des métriques)
VPA     : combien de ressources ?  (requests/limits, nécessite un redémarrage)
Cluster
Autoscaler : combien de nodes ?    (déclenché par des Pods non planifiables)
KEDA    : scaling sur événements   (files de messages, cron, métriques externes)
```

## HorizontalPodAutoscaler

Le plus courant. Nécessite metrics-server pour les métriques CPU/mémoire, ou un adaptateur pour les métriques custom (Prometheus Adapter).

```yaml
apiVersion: autoscaling/v2
kind: HorizontalPodAutoscaler
metadata:
  name: mon-app
  namespace: production
spec:
  scaleTargetRef:
    apiVersion: apps/v1
    kind: Deployment
    name: mon-app
  minReplicas: 2
  maxReplicas: 10
  metrics:
    - type: Resource
      resource:
        name: cpu
        target:
          type: Utilization          # % des requests CPU
          averageUtilization: 70
    - type: Resource
      resource:
        name: memory
        target:
          type: AverageValue         # valeur absolue, pas un %
          averageValue: 500Mi
    # Métrique custom via Prometheus Adapter
    # - type: Pods
    #   pods:
    #     metric:
    #       name: http_requests_per_second
    #     target:
    #       type: AverageValue
    #       averageValue: "1000"
  behavior:
    scaleUp:
      stabilizationWindowSeconds: 0
      policies:
        - type: Percent
          value: 100                 # doublement possible par période
          periodSeconds: 60
    scaleDown:
      stabilizationWindowSeconds: 300   # 5 min de stabilisation avant de réduire
      policies:
        - type: Percent
          value: 25
          periodSeconds: 60
```

Points clés :

- `averageUtilization: 70` : 70 % des requests CPU. Sans requests définis sur les conteneurs, le HPA ne peut pas fonctionner.
- Le comportement par défaut est prudent : montée rapide, descente lente. `behavior` permet d'inverser selon l'application.
- `minReplicas: 2` minimum pour la disponibilité, jamais 1 sur un service de production.

### Commandes

```bash
kubectl get hpa -A
kubectl describe hpa mon-app       # conditions : la métrique est-elle lue ?
kubectl top pods -l app=mon-app    # comparer à la cible
kubectl get hpa mon-app -o jsonpath='{.status.currentMetrics}'

# Création rapide (CPU uniquement)
kubectl autoscale deployment mon-app --min=2 --max=10 --cpu-percent=70

# Voir les événements de scaling
kubectl get events --field-selector involvedObject.kind=HorizontalPodAutoscaler
```

## VerticalPodAutoscaler

Ajuste automatiquement les requests et limits. Deux usages : en mode `Auto` (applique et redémarre les Pods) ou en mode recommandation seule (`Off`), qui sert à calibrer les requests manuellement sans risque.

```yaml
apiVersion: autoscaling.k8s.io/v1
kind: VerticalPodAutoscaler
metadata:
  name: mon-app
spec:
  targetRef:
    apiVersion: apps/v1
    kind: Deployment
    name: mon-app
  updateMode: "Off"              # Off : recommandations sans application
  resourcePolicy:
    containerPolicies:
      - containerName: web
        minAllowed:
          cpu: 100m
          memory: 128Mi
        maxAllowed:
          cpu: 2
          memory: 4Gi
```

```bash
kubectl get vpa mon-app -o yaml | grep -A 10 recommended
# recommandations : lowerBound, target, uncappedTarget, upperBound
```

Le mode `Off` est le plus utile en pratique : laisser tourner quelques jours, puis fixer les requests d'après les recommandations, sans conflit avec un HPA.

## Cluster Autoscaler

Ajoute ou retire des nodes selon les Pods non planifiables (Pending faute de ressources) et l'under-utilisation. Nécessite un environnement élastique (cloud, ou cluster-api).

```bash
# Déployé via Helm selon le fournisseur (AWS, GCP, Azure, OVH...)
helm install cluster-autoscaler cluster-autoscaler/cluster-autoscaler \
  -n kube-system \
  --set autoDiscovery.clusterName=mon-cluster \
  --set awsRegion=eu-west-1
```

```bash
kubectl get pods -n kube-system | grep autoscaler
kubectl logs -n kube-system deploy/cluster-autoscaler | grep -i scaling
kubectl describe nodes | grep -E 'Name:|Allocated resources' -A 3
```

Pour l'attraction des nodes, les Pods échouant à se planifier doivent avoir des requests cohérents : le Cluster Autoscaler n'ajoute un node que si les requests le justifient. Les Pods à requests vides ne déclenchent jamais d'ajout.

## KEDA : scaling sur événements

Pour scaler selon la profondeur d'une file (Kafka, RabbitMQ, SQS), un cron, ou toute métrique externe :

```yaml
apiVersion: keda.sh/v1alpha1
kind: ScaledObject
metadata:
  name: consommateur-queue
spec:
  scaleTargetRef:
    name: consommateur
  minReplicaCount: 0            # scale à zéro, idéal pour les traitements par lot
  maxReplicaCount: 20
  triggers:
    - type: rabbitmq
      metadata:
        queueName: import
        mode: QueueLength
        value: "100"            # 1 réplica par tranche de 100 messages
```

## Combinaisons et cas limites

- HPA + VPA sur CPU simultanés : conflit, le VPA modifie les requests dont le HPA dépend. Les choisir : VPA en mode `Off`, ou HPA sur métriques custom seulement.
- HPA + Cluster Autoscaler : combinaison saine et courante, le HPA demande des Pods, le Cluster Autoscaler fournit des nodes.
- Un HPA sur CPU avec des applications à démarrage lent : pic de charge, Pods créés mais pas prêts, le HPA continue d'en ajouter sans effet mesurable. Mitigation : startupProbe et maxReplicas raisonnable.

## Pièges courants

- HPA sans requests CPU définis sur les conteneurs : `unknown` sur la métrique, le HPA ne scale jamais. Vérifier avec `kubectl describe hpa` (condition `AbleToScale`, `ScalingActive`).
- VPA en mode `Auto` avec des Pods qui ne redémarrent pas proprement : le VPA évince et recrée les Pods, ce qui interrompt le trafic. Prévoir un PodDisruptionBudget.
- Cluster Autoscaler et Pods impossibles à planifier pour une autre raison (affinité impossible, taint non toléré) : le CA ajoute des nodes sans succès et peut gonfler le cluster inutilement. Les événements du Pod en Pending montrent la vraie raison.
- maxReplicas trop bas : la saturation arrive avant que le scaling aide ; trop haut : le cluster gonfle et la facture avec. Dimensionner à partir de la charge réelle mesurée.
- Le HPA ne descend pas sous `minReplicas` même si la charge est nulle : normal, c'est le but. Pour scaler à zéro, utiliser KEDA.
- Métriques custom via adapter mal configurées : le HPA passe en `FailedGetScale` et se fige sur les réplicas courants. Surveiller les événements du HPA.
- Les limites de ressources des Pods par node (allocatable) sont inférieures à la capacité physique : un node annoncé à 8 Go héberge moins que 8 Go de Pods. Les calculs de capacité doivent s'appuyer sur `kubectl describe node`, pas sur la taille d'instance.
- Pourcentage du HPA calculé sur les requests, pas sur la consommation réelle : des requests mal calibrés faussent toute la politique de scaling. Calibrer d'abord (VPA en recommandation), scaler ensuite.

## Références

- https://kubernetes.io/docs/tasks/run-application/horizontal-pod-autoscale/
- https://github.com/kubernetes/autoscaler/tree/master/vertical-pod-autoscaler
- https://github.com/kubernetes/autoscaler/tree/master/cluster-autoscaler
- https://keda.sh/docs/latest/
