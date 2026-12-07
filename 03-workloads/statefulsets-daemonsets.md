# StatefulSets et DaemonSets

## Contexte

Ces deux contrôleurs couvrent les besoins que le Deployment ne gère pas : le StatefulSet donne une identité stable aux Pods (nom, DNS, stockage persistant attaché), le DaemonSet garantit un Pod par node. Bases de données, files de messages et clusters à quorum relèvent du StatefulSet ; agents de logs, CNI, node-exporter relèvent du DaemonSet.

## StatefulSet

### Ce qui change face à un Deployment

- Pods nommés de façon stable et prévisible : `web-0`, `web-1`, `web-2`. Un Pod recréé reprend le même nom, la même identité DNS et son volume.
- DNS stable : `web-0.web.production.svc.cluster.local`. C'est le mécanisme par lequel un cluster à quorum se retrouve après un redémarrage.
- Démarrage et arrêt ordonnés : `web-1` n'est créé qu'une fois `web-0` Ready ; à la suppression, c'est l'ordre inverse. Chaque Pod attend le suivant (sauf `podManagementPolicy: Parallel`).
- Volumes attachés à l'identité : chaque Pod a son PVC créé depuis un `volumeClaimTemplate`, et ce volume le suit de node en node.

### Manifest de référence

```yaml
apiVersion: apps/v1
kind: StatefulSet
metadata:
  name: postgres
  namespace: production
spec:
  serviceName: postgres          # obligatoire : headless Service existant
  replicas: 3
  revisionHistoryLimit: 10
  podManagementPolicy: OrderedReady   # ou Parallel (plus rapide, pas d'ordre garanti)
  updateStrategy:
    type: RollingUpdate
    rollingUpdate:
      partition: 0              # > 0 : seuls les Pods d'index >= partition sont mis à jour
  selector:
    matchLabels:
      app: postgres
  template:
    metadata:
      labels:
        app: postgres
    spec:
      terminationGracePeriodSeconds: 60   # laisser le temps au noyau de s'arrêter proprement
      containers:
        - name: postgres
          image: postgres:16
          ports:
            - containerPort: 5432
              name: pg
          env:
            - name: POSTGRES_PASSWORD
              valueFrom:
                secretKeyRef:
                  name: postgres-secret
                  key: password
          volumeMounts:
            - name: data
              mountPath: /var/lib/postgresql/data
  volumeClaimTemplates:
    - metadata:
        name: data
      spec:
        accessModes: ["ReadWriteOnce"]
        storageClassName: fast-ssd
        resources:
          requests:
            storage: 100Gi
```

Le headless Service associé (clusterIP: None) est indispensable : c'est lui qui fournit les enregistrements DNS par Pod.

### Déploiement progressif avec partition

Le champ `partition` permet un canary par index : avec `partition: 2` et 3 réplicas, seul `postgres-2` passe à la nouvelle version. Vérifier, puis descendre la partition à 1, puis 0.

```bash
kubectl patch statefulset postgres -p '{"spec":{"updateStrategy":{"rollingUpdate":{"partition":2}}}}'
```

### Commandes utiles

```bash
kubectl get statefulset postgres
kubectl get pods -l app=postgres -o wide
kubectl get pvc                                  # data-postgres-0, data-postgres-1...
kubectl rollout status statefulset/postgres
kubectl rollout history statefulset/postgres
kubectl delete pod postgres-1                    # recréé à l'identique, même PVC
kubectl scale statefulset postgres --replicas=5  # agrandit (après) et rétrécit (depuis la fin)

# Vérifier le DNS par Pod depuis un Pod du cluster
kubectl run dns-check --rm -it --image=busybox:1.36 --restart=Never \
  -- nslookup postgres-0.postgres.production.svc.cluster.local
```

### Pièges courants

- Le StatefulSet ne gère pas les rôles applicatifs (master, réplica) : c'est à l'application ou à un opérateur de décider qui est primaire. Utiliser un opérateur (PostgreSQL Operator, Strimzi pour Kafka) dès que la logique de réplication dépasse l'identité.
- Supprimer le StatefulSet ne supprime pas les PVC : les volumes survivent, ce qui protège les données mais laisse du stockage orphelin. Les supprimer explicitement si le cluster doit vraiment partir.
- Agrandir puis rétrécir rapidement laisse des PVC inutilisés : les répliques retirées gardent leurs volumes, dont le coût continue de courir.
- `podManagementPolicy: Parallel` accélère le démarrage mais casse la garantie d'ordre : ne l'utiliser que si l'application gère elle-même sa cohérence.
- Le `serviceName` doit référencer un Service headless qui existe, sans quoi le DNS par Pod ne fonctionne pas et les Pods ne se retrouvent pas.
- Les mises à jour d'un cluster à quorum (3 membres qui redémarrent un par un) exigent que chaque Pod redevienne Ready avant le suivant : c'est le comportement OrderedReady, ne pas le contourner avec `--force`.
- Volume attaché non détachable : un Pod bloqué en `Terminating` sur un node mort peut empêcher le recréé de monter son PVC (mode ReadWriteOnce). Le détachement forcé dépend du plugin de stockage.

## DaemonSet

### Principe

Un Pod par node (ou par sous-ensemble de nodes, via un selector/nodeAffinity), recréé automatiquement sur chaque node ajouté et retiré de chaque node supprimé. Les mises à jour se font node par node, jamais en masse par défaut.

### Manifest de référence

```yaml
apiVersion: apps/v1
kind: DaemonSet
metadata:
  name: node-agent
  namespace: kube-system
spec:
  updateStrategy:
    type: RollingUpdate
    rollingUpdate:
      maxUnavailable: 1          # nombre de nodes dont l'agent peut être absent
      maxSurge: 0                # l'inverse (surge) accélère au prix de 2 agents par node
  revisionHistoryLimit: 10
  selector:
    matchLabels:
      app: node-agent
  template:
    metadata:
      labels:
        app: node-agent
    spec:
      hostNetwork: true          # souvent nécessaire : agents qui écoutent sur le réseau du node
      hostPID: false
      tolerations:               # indispensable pour tourner aussi sur les nodes control-plane
        - key: node-role.kubernetes.io/control-plane
          operator: Exists
          effect: NoSchedule
      nodeSelector:
        kubernetes.io/os: linux
      containers:
        - name: agent
          image: registry.example.com/node-agent:2.1.0
          securityContext:
            privileged: false
            readOnlyRootFilesystem: true
          resources:
            requests:
              cpu: "50m"
              memory: "64Mi"
            limits:
              cpu: "200m"
              memory: "256Mi"
          volumeMounts:
            - name: varlog
              mountPath: /var/log
              readOnly: true
            - name: proc
              mountPath: /host/proc
              readOnly: true
      volumes:
        - name: varlog
          hostPath:
            path: /var/log
            type: Directory
        - name: proc
          hostPath:
            path: /proc
            type: Directory
```

### Commandes utiles

```bash
kubectl get daemonset -A                       # la plupart des agents système vivent ici
kubectl get pods -o wide -n kube-system        # vérifier : un Pod par node
kubectl describe ds node-agent
kubectl rollout status ds/node-agent
kubectl rollout restart ds/node-agent
kubectl rollout undo ds/node-agent
kubectl delete ds node-agent --cascade=foreground  # retire aussi les Pods sur chaque node
```

### Pièges courants

- Sans tolerations sur `node-role.kubernetes.io/control-plane`, l'agent ne tourne pas sur les nodes du control plane : pour un agent de logs ou un CNI, c'est une fenêtre d'observabilité manquante.
- `hostNetwork: true` sans gestion des conflits de ports : deux agents qui écoutent le même port font échouer le démarrage de l'un des deux sur chaque node.
- Les DaemonSets ne respectent pas les limites de ressources par défaut : sans requests/limits, un agent en fuite peut affamer le node entier. Les limiter explicitement.
- Un DaemonSet est recréé sur les nodes isolés (`NotReady`) dès qu'ils reviennent : vérifier `kubectl get pods -o wide` par node après un incident, certains agents peuvent rester absents.
- `maxUnavailable` en pourcentage sur un petit cluster (3 nodes) peut être arrondi à 1 de toute façon ; sur un grand cluster, un pourcentage évite de figer trop de nodes à la fois.
- Mettre à jour un DaemonSet critique (CNI, kube-proxy) en `OnDelete` exige de vider chaque node manuellement : stratégie plus lente mais parfois exigée pour des composants réseau.

## Quand choisir quoi

| Besoin | Contrôleur |
|---|---|
| Service sans état, réplicas interchangeables | Deployment |
| Identité stable, stockage par Pod, quorum | StatefulSet |
| Un agent par node | DaemonSet |
| Tâche finie, une fois ou par planning | Job / CronJob |

## Références

- https://kubernetes.io/docs/concepts/workloads/controllers/statefulset/
- https://kubernetes.io/docs/concepts/workloads/controllers/daemonset/
- https://kubernetes.io/docs/tasks/run-application/create-stateful-set/
