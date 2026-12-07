# Pods

## Contexte

Le Pod est la plus petite unité déployable de Kubernetes : un ou plusieurs conteneurs qui partagent le même network namespace (même IP), le même IPC et peuvent partager des volumes. Les objets de plus haut niveau (Deployment, StatefulSet, DaemonSet, Job) pilotent les Pods ; créer un Pod seul reste réservé au débogage et aux charges non gérées.

## Manifest de référence

```yaml
apiVersion: v1
kind: Pod
metadata:
  name: mon-app
  labels:
    app: mon-app
spec:
  restartPolicy: Always               # Always (défaut), OnFailure, Never
  terminationGracePeriodSeconds: 30   # délai avant SIGKILL après le SIGTERM
  serviceAccountName: mon-service-account
  securityContext:                    # context de sécurité au niveau Pod
    runAsNonRoot: true
    runAsUser: 1000
    fsGroup: 2000
    seccompProfile:
      type: RuntimeDefault
  initContainers:
    - name: init-conf
      image: busybox:1.36
      command: ["sh", "-c", "echo initialisation && chmod 600 /data/secret.key"]
      volumeMounts:
        - name: data
          mountPath: /data
  containers:
    - name: web
      image: registry.example.com/mon-app:1.5.0
      imagePullPolicy: IfNotPresent
      ports:
        - name: http
          containerPort: 8080
      command: ["/app/start"]         # remplace l'ENTRYPOINT de l'image
      args: ["--port", "8080"]        # remplace le CMD
      env:
        - name: LOG_LEVEL
          value: "info"
        - name: DB_PASSWORD
          valueFrom:
            secretKeyRef:
              name: db-credentials
              key: password
      resources:
        requests:
          memory: "256Mi"
          cpu: "250m"
        limits:
          memory: "512Mi"
          cpu: "1"
      readinessProbe:
        httpGet:
          path: /healthz
          port: 8080
        initialDelaySeconds: 5
        periodSeconds: 10
      livenessProbe:
        httpGet:
          path: /healthz
          port: 8080
        initialDelaySeconds: 15
        periodSeconds: 20
        failureThreshold: 3
      startupProbe:
        httpGet:
          path: /healthz
          port: 8080
        failureThreshold: 30
        periodSeconds: 5
      securityContext:
        allowPrivilegeEscalation: false
        readOnlyRootFilesystem: true
        capabilities:
          drop: ["ALL"]
      volumeMounts:
        - name: data
          mountPath: /data
        - name: tmp
          mountPath: /tmp
  volumes:
    - name: data
      persistentVolumeClaim:
        claimName: mon-app-pvc
    - name: tmp
      emptyDir: {}
```

## Probes : les trois sondes

| Sonde | Question posée | Conséquence d'un échec |
|---|---|---|
| startupProbe | L'application a-t-elle fini de démarrer ? | Redémarrage du conteneur ; bloque liveness/readiness tant qu'elle ne passe pas |
| livenessProbe | Le conteneur est-il en vie ? | Redémarrage du conteneur (status Restarting) |
| readinessProbe | Le conteneur est-il prêt à servir ? | Retrait du Pod des Services/Endpoints, sans redémarrage |

Réflexe essentiel : une application lente au démarrage a besoin d'une startupProbe, sinon la liveness la tue en boucle avant qu'elle soit prête. Un Pod en CrashLoopBackOff avec une livenessProbe trop agressive est le cas d'école.

Types de sondes : `httpGet`, `tcpSocket`, `exec`, `grpc`. Préférer un endpoint applicatif léger (`/healthz`) plutôt qu'une dépendance externe (une base de données tombée ne doit pas tuer tous les Pods via liveness).

## Ressources : requests et limits

- `requests` : réservé par le scheduler pour choisir un node, sert aussi au calcul de la qualité de service (QoS).
- `limits` : plafond. CPU est throttlé, mémoire déclenche un OOMKill du conteneur au dépassement.

```bash
kubectl top pod mon-app --containers    # vérifier la consommation réelle
kubectl describe node <node>            # Allocated resources : vs requests
```

Qualités de service : `Guaranteed` (requests = limits), `Burstable` (requests < limits), `BestEffort` (rien). En cas de pression mémoire sur le node, les Pods BestEffort sont tués en premier.

## Affinité et placement

```yaml
spec:
  nodeSelector:
    kubernetes.io/arch: amd64
  tolerations:
    - key: workload
      operator: Equal
      value: batch
      effect: NoSchedule
  affinity:
    nodeAffinity:
      requiredDuringSchedulingIgnoredDuringExecution:
        nodeSelectorTerms:
          - matchExpressions:
              - key: kubernetes.io/os
                operator: In
                values: [linux]
    podAntiAffinity:
      preferredDuringSchedulingIgnoredDuringExecution:
        - weight: 100
          podAffinityTerm:
            labelSelector:
              matchLabels:
                app: mon-app
            topologyKey: kubernetes.io/hostname
```

L'anti-affinité (ou `topologySpreadConstraints` pour une répartition équilibrée par zone) évite de concentrer tous les réplicas sur le même node : sans elle, la panne d'un node fait tomber toute l'application.

## Cycle de vie

Phases d'un Pod : `Pending` (pas encore planifié ou conteneurs en création), `Running`, `Succeeded`, `Failed`, `Unknown`. Le statut d'un Pod seul ne raconte pas tout : les statuts de conteneurs (`Waiting`, raison `CrashLoopBackOff`, `ImagePullBackOff`) sont dans les details.

### Arrêt propre

1. Le Pod reçoit le signal de terminaison et passe en `Terminating`.
2. Le Pod est retiré des Endpoints (les Services cessent de lui envoyer du trafic) et l'événement `preStop` s'exécute en parallèle.
3. Le SIGTERM est envoyé aux conteneurs.
4. Après `terminationGracePeriodSeconds` : SIGKILL.

```yaml
      lifecycle:
        preStop:
          exec:
            command: ["sh", "-c", "sleep 5"]   # laisse le temps aux Endpoints de se vider
```

Sans ce délai, un Pod peut encore recevoir du trafic après avoir commencé son arrêt : cause classique de 502 en fin de déploiement.

## Commandes utiles

```bash
# Créer un Pod jetable pour déboguer
kubectl run debug --rm -it --image=busybox:1.36 --restart=Never -- sh

# Observations
kubectl get pod mon-app -o wide
kubectl describe pod mon-app          # events en bas, conditions, statuts de conteneurs
kubectl logs -f mon-app -c web
kubectl logs mon-app --previous
kubectl get pod mon-app -o jsonpath='{.status.containerStatuses[*].state}'

# Pod éphémère dans un Pod déjà en cours (debug sans redémarrer l'app)
kubectl debug -it mon-app --image=busybox:1.36 --target=web

# Forcer un Pod à se recréer (l'équivalent Pod du restart)
kubectl delete pod mon-app --grace-period=0 --force

# Voir les Pods par node
kubectl get pods -A -o wide --field-selector spec.nodeName=<node>
```

## Un Pod, plusieurs conteneurs

Les conteneurs d'un Pod partagent IP et volumes : c'est le pattern sidecar (proxy, agent de logs, sync de fichiers). L'init container démarre avant et doit réussir. Depuis Kubernetes 1.29 environ, les sidecars natifs (conteneur d'init avec `restartPolicy: Always`) démarrent avant les conteneurs principaux et restent actifs pendant la terminaison ordonnée du Pod.

```yaml
  initContainers:
    - name: proxy-sidecar
      image: envoyproxy/envoy\:v1.31
      restartPolicy: Always        # fait de ce conteneur un sidecar natif
```

## Pièges courants

- Pas de readinessProbe : le Pod reçoit du trafic pendant qu'il charge sa configuration, erreurs 5xx au démarrage et à chaque déploiement.
- LivenessProbe qui teste une dépendance externe : la base tombe, tous les Pods redémarrent en boucle, la panne s'amplifie. La liveness teste le conteneur lui-même.
- Oublier les requests : le Pod est planifié n'importe où, la QoS devient BestEffort et le Pod est le premier tué sous pression mémoire.
- `command` remplace l'ENTRYPOINT et `args` remplace le CMD de l'image ; spécifier seulement `args` fonctionne souvent, mais le comportement dépend de l'image. Vérifier avec `kubectl exec <pod> -- ps`.
- `readOnlyRootFilesystem: true` sans monter d'`emptyDir` sur `/tmp` provoque des erreurs d'écriture aléatoires selon les applications.
- Un Pod seul n'est jamais redémarré sur un autre node : si le node meurt, le Pod est perdu. Toute charge sérieuse passe par un Deployment ou un Job.
- Le champ `ports` est déclaratif : ne pas l'utiliser comme mécanisme d'exposition, c'est le rôle des Services.
- OOMKill déguisé : le conteneur est tué et le Pod repart en boucle. Vérifier `kubectl describe pod` (mention `OOMKilled` dans `Last State`) avant de soupçonner l'application.

## Références

- https://kubernetes.io/docs/concepts/workloads/pods/
- https://kubernetes.io/docs/tasks/configure-pod-container/configure-liveness-readiness-startup-probes/
- https://kubernetes.io/docs/concepts/scheduling-eviction/assign-pod-node/
