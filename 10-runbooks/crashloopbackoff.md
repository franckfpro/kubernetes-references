# Runbook : CrashLoopBackOff

## Symptômes

- `kubectl get pods` montre un Pod en `CrashLoopBackOff`, avec un `RESTARTS` qui augmente.
- L'application est indisponible ou partiellement indisponible (un réplica sur plusieurs).
- Le backoff est progressif : 10 s, 20 s, 40 s... jusqu'à 5 min entre deux tentatives, et un conteneur qui redémarre en moins d'une seconde n'a presque jamais le temps de logguer.

```bash
kubectl get pods -n production | grep CrashLoop
kubectl get pod mon-pod -n production \
  -o custom-columns='NAME:.metadata.name,RESTARTS:.status.containerStatuses[*].restartCount,LAST_STATE:.status.containerStatuses[*].lastState.terminated.reason'
```

## Diagnostic en 5 commandes

Exécuter dans l'ordre ; chaque commande élimine une classe de causes.

```bash
# 1. La cause immédiate est dans les événements
kubectl describe pod mon-pod -n production | sed -n '/Events:/,$p'

# 2. Pourquoi le conteneur précédent est-il mort ?
kubectl logs mon-pod -n production --previous --tail=50

# 3. L'application a-t-elle le temps de logguer ?
kubectl get pod mon-pod -n production \
  -o jsonpath='{.status.containerStatuses[0].lastState.terminated.exitCode}'

# 4. Y a-t-il une OOMKilled (exit 137) ?
kubectl get pod mon-pod -n production \
  -o jsonpath='{.status.containerStatuses[*].lastState.terminated.reason}'

# 5. La sonde liveness tue-t-elle le conteneur ?
kubectl get pod mon-pod -n production \
  -o jsonpath='{.spec.containers[*].livenessProbe}'
```

## Causes et corrections

### Exit code 1 : erreur applicative au démarrage

Le cas le plus fréquent. Les logs précédents contiennent l'exception exacte.

Causes types : configuration manquante (variable d'environnement, Secret, ConfigMap), dépendance indisponible au démarrage (base de données, service distant), commande incorrecte (`command`/`args` mal formés), version d'image incompatible avec la config.

```bash
kubectl logs mon-pod --previous | tail -30   # l'exception dit tout
kubectl get pod mon-pod -o jsonpath='{.spec.containers[0].command}{"\n"}{.spec.containers[0].args}'
```

Corrections selon la cause : créer le Secret/ConfigMap manquant, vérifier l'ordre de démarrage (initContainer qui attend la dépendance, ou retry applicatif), corriger le manifest, reposer sur la version d'image précédente (`kubectl rollout undo`).

### Exit code 137 : OOMKilled

Le conteneur a dépassé sa limite mémoire. Deux natures :

- Vraie sous-dimensionnement : consommation stable proche de la limite. Corriger en augmentant `limits.memory` (et `requests` dans la même proportion).
- Fuite mémoire : la consommation grimpe indéfiniment. Augmenter la limite ne fait que décaler le problème ; profiler l'application.

```bash
kubectl top pod mon-pod --containers          # consommation actuelle vs limites
kubectl get pod mon-pod -o jsonpath='{.spec.containers[0].resources}'
```

Vérifier aussi `kubectl describe node <node>` : un node sous MemoryPressure évince les Pods avec un exit 137 sans que ce soit la limite du conteneur.

### Exit code 0 ou 143 : arrêt immédiat

Le conteneur sort normalement (0) ou est tué par SIGTERM (143) juste après le démarrage. Causes types : commande qui se termine (script ponctuel dans un Deployment), PID 1 qui fork et se termine, livenessProbe qui tue immédiatement (pas d'init container ou startupProbe), `preStop` qui sort sans erreur.

### LivenessProbe trop agressive

Le conteneur tourne mais est redémarré par la sonde. Signature : `RESTARTS` qui augmente, logs sans exception applicative, `Last State: Terminated, Reason: Error` sans OOMKilled, et un Pod qui passe parfois Ready quelques secondes.

```bash
# Comparer le délai de démarrage réel au configuré
kubectl logs mon-pod --previous | grep -i 'started\|listening'
kubectl get pod mon-pod -o jsonpath='{.spec.containers[0].livenessProbe}'
```

Corrections : ajouter une `startupProbe` (le remède de référence), allonger `initialDelaySeconds` et `failureThreshold`, alléger l'endpoint de sonde. Vérifier que la liveness ne teste pas une dépendance externe (base de données tombée : tous les Pods redémarrent en boucle, voir la fiche pods.md).

### Config ou Secret manquant

Signature : `CreateContainerConfigError` avant le CrashLoop, ou crash au démarrage avec une clé absente.

```bash
kubectl get secret,configmap -n production | grep <nom-attendu>
kubectl describe pod mon-pod | grep -i 'config\|secret'
```

### Image ou commande incorrecte

```bash
# Commande inexistante dans l'image : crash immédiat, logs vides ou "no such file"
kubectl get pod mon-pod -o jsonpath='{.spec.containers[0].command}'
kubectl debug -it mon-pod --image=busybox:1.36 --target=web -- ls /app
```

Vérifier l'ENTRYPOINT et le CMD de l'image (`kubectl exec` sur une variante qui démarre, ou inspecter l'image localement).

## Approfondissement

Quand les logs ne suffisent pas :

```bash
# Debug avec un conteneur éphémère injecté (sans arrêter l'app)
kubectl debug -it mon-pod --image=nicolaka/netshoot --target=web

# Reproduire hors Kubernetes : la cause est-elle dans l'image ou dans le cluster ?
docker run --rm -it --entrypoint sh registry.example.com/mon-app:1.5.0

# Comparer avec un Pod sain du même Deployment
kubectl get pods -l app=mon-app -n production
kubectl diff <(kubectl get pod <sain> -o yaml) <(kubectl get pod mon-pod -o yaml)
```

Si un seul Pod parmi plusieurs est en CrashLoopBackOff : problème spécifique au Pod (état local, volume, node) et non au Deployment. Si tous les Pods d'un réplica échouent : cause de configuration, d'image ou de dépendance.

## Mesures d'urgence

- Restaurer la dernière version saine : `kubectl rollout undo deployment/mon-app -n production`.
- Désactiver temporairement le déploiement défaillant (`kubectl scale deployment mon-app --replicas=0`) si l'application est critique et le correctif long : mieux vaut une indisponibilité assumée qu'un crash en boucle qui consomme des ressources.
- Ne pas éteindre la livenessProbe pour "faire taire" le problème : le Pod cesse de redémarrer mais reste en échec, la cause est toujours là et la sonde reviendra.

## Prévention

- Une startupProbe sur toute application à démarrage lent : c'est la protection de référence contre le faux CrashLoopBackOff.
- Les ConfigMaps et Secrets référencés existent dans chaque environnement : vérifier les manifests d'un nouvel environnement avant le premier déploiement.
- Des limites mémoire calibrées (p95 de consommation + marge) plutôt que des valeurs par défaut copiées.
- Un endpoint de liveness léger qui ne teste que le process, jamais les dépendances.
- Le déploiement en canary (partition StatefulSet, `weight` Gateway API) pour détecter un crash de réplica avant qu'il n'atteigne tous les réplicas.
- Les CI/CD qui testent le démarrage réel de l'image (health check après déploiement) avant la promotion.

## Liens

- Fiche pods.md (probes, cycle de vie, restartPolicy)
- Fiche secrets-configmaps.md (config manquante)
- Fiche troubleshooting.md (arbre de décision complet)
- https://kubernetes.io/docs/tasks/debug/debug-application/debug-pods/
