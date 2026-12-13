# Runbook : OOMKilled

## Symptômes

- Conteneur redémarré avec `Reason: OOMKilled` et exit code 137.
- Sur un Deployment : réplicas qui redémarrent de façon récurrente, sans exception applicative dans les logs.
- Pod `Running` puis `CrashLoopBackOff` avec des cycles de consommation mémoire qui montent puis tombent à zéro (signature de l'OOMKill : la mémoire est libérée au redémarrage).

```bash
kubectl get pods -A \
  -o custom-columns='NS:.metadata.namespace,POD:.metadata.name,REASON:.status.containerStatuses[*].lastState.terminated.reason,EXIT:.status.containerStatuses[*].lastState.terminated.exitCode' \
  | grep -E 'OOMKilled|137'
```

## Distinguer les deux OOMKill

Même raison, deux causes radicalement différentes, deux corrections opposées :

| Cause | Signature | Correction |
|---|---|---|
| Limite du conteneur dépassée | `Last State: OOMKilled` sur le conteneur, consommation qui grimpe vers la limite | Augmenter les limites, ou corriger la fuite |
| Pression mémoire du node | Le node est en `MemoryPressure`, plusieurs Pods touchés sans limite franchie | Soulager le node, calibrer les requests |

Le diagnostic commence toujours par déterminer laquelle des deux est en cause.

## Diagnostic en 6 commandes

```bash
# 1. Cause et exit code
kubectl describe pod mon-pod -n production | grep -A 8 'Last State'

# 2. Limite mémoire configurée
kubectl get pod mon-pod -n production \
  -o jsonpath='{.spec.containers[*].name}{"\t"}{.spec.containers[*].resources.limits.memory}{"\n"}'

# 3. Consommation actuelle (le Pod a-t-il redémarré depuis ?)
kubectl top pod mon-pod --containers -n production

# 4. Historique : Prometheus, working set vs limite
# container_memory_working_set_bytes{pod="mon-pod"} / limite

# 5. Le node est-il sous pression ?
kubectl describe node <node> | sed -n '/Conditions:/,/Allocated/p'
kubectl top node <node>

# 6. Nombre de redémarrages (fréquence de l'OOMKill)
kubectl get pod mon-pod -n production \
  -o jsonpath='{.status.containerStatuses[0].restartCount}'
```

### Fuite ou sous-dimensionnement

La distinction se fait sur la courbe de consommation (Prometheus, `container_memory_working_set_bytes`) :

- Courbe qui monte linéairement jusqu'à la limite, sans plateau : fuite mémoire. Augmenter la limite ne fait que décaler l'OOMKill.
- Consommation stable autour de 90-100 % de la limite : sous-dimensionnement. Augmenter les limites (et requests dans la même proportion).
- Pic ponctuel (traitement d'un gros lot, chargement d'un cache) : calibrer sur le pic, ou lisser le traitement.

```promql
# Courbe à observer sur 24 h ou 7 j
container_memory_working_set_bytes{namespace="production", pod=~"mon-pod-.*"}
```

## Causes et corrections

### Limite trop basse

```bash
kubectl set resources deployment/mon-app -n production \
  --containers=web \
  --limits=memory=1Gi --requests=memory=1Gi
```

La valeur cible : p95 de consommation mesuré, plus une marge de 20-30 %. Ni `requests = limits` systématique (gaspillage si la consommation varie), ni requests bien en dessous (risque d'éviction sous pression du node).

### Fuite mémoire applicative

L'augmentation de limite est un pansement. Les pistes :

- Profiler l'application (heap dump, pprof pour Go, JFR pour Java, tracemalloc pour Python).
- Vérifier les caches non bornés (dictionnaires, listes qui grandissent), les sessions non expirées, les buffers non libérés.
- Vérifier les versions des bibliothèques connues pour des fuites (clients HTTP, drivers).

### JVM : la casse-tête classique

Une JVM calibre sa heap en fonction de la mémoire visible du conteneur, mais alloue aussi de la mémoire hors heap (Metaspace, threads, buffers) :

```yaml
# Sur les JVM récentes : laisser la JVM suivre les limites cgroup
env:
  - name: JAVA_TOOL_OPTIONS
    value: "-XX:MaxRAMPercentage=75.0 -XX:InitialRAMPercentage=50.0"
# Heap = 75 % de la limite : 25 % restent pour le non-heap.
# Ne PAS utiliser -Xmx seul : il ignore la limite du conteneur.
```

Un OOMKill JVM sans exception dans les logs et avec une heap apparemment saine pointe presque toujours vers le non-heap.

### Pression mémoire du node (éviction)

Le Pod est tué sans avoir atteint sa limite, parce que le node manque de mémoire. Le kubelet évince d'abord les Pods `BestEffort`, puis les `Burstable` dépassant leurs requests.

```bash
kubectl describe node <node> | grep -A 3 MemoryPressure
kubectl get pods -n production \
  -o custom-columns='POD:.metadata.name,QOS:.status.qosClass,MEM_REQ:.spec.containers[*].resources.requests.memory,MEM_LIM:.spec.containers[*].resources.limits.memory'
```

Corrections : définir des requests réalistes (les Pods sans requests sont évacués en premier), réduire la densité du node, ajouter des nodes.

### Sidecars et init containers oubliés

La limite s'applique par conteneur, mais la mémoire du Pod est la somme des conteneurs : un sidecar limité à 2 Gi peut faire basculer le Pod sous pression du node. Vérifier toutes les limites du Pod, pas seulement celle du conteneur principal.

## Approfondissement

```bash
# Analyser un Pod qui vient d'être OOMKillé : heap dans les derniers logs applicatifs
kubectl logs mon-pod --previous | tail -100

# Test de charge contrôlé : reproduire l'OOMKill en staging
# avec un outil type hey ou k6, en surveillant la courbe mémoire

# VPA en mode recommandation : calibration à froid
kubectl get vpa mon-app -o jsonpath='{.status.recommendation}'
```

## Mesures d'urgence

- Augmenter la limite mémoire du Deployment (rollout automatique) : `kubectl set resources`. Le redémarrage est progressif, l'application reste disponible si plusieurs réplicas tournent.
- Si la fuite est connue et non corrigeable à court terme : un CronJob qui redémarre le Deployment régulièrement est un pansement assumé (et documenté), pas une correction.
- En cas de pression sur le node : cordonner le node pour éviter les nouvelles affectations pendant l'investigation.
- Ne pas supprimer la limite mémoire "pour laisser respirer" : le Pod devient best-effort au niveau mémoire du node et sera le premier évacué.

## Prévention

- Requests et limits calibrés à partir de mesures réelles (VPA en recommandation, puis valeurs fixées), jamais copiés d'un manifest modèle.
- Une limite basse en staging pour détecter les pics de consommation tôt, une limite en production calibrée sur les pics mesurés.
- Les applications avec cache mémoire configuré avec une taille maximale explicite (cache borné, taille de pool fixée).
- Une alerte Prometheus sur le ratio working set / limite > 85 %, avec une durée `for: 15m` : l'alerte précède l'OOMKill.
- Les tests de charge en CI qui surveillent la consommation mémoire, pas seulement les codes de réponse.
- Les JVM avec `MaxRAMPercentage`, jamais `-Xmx` seul, dans les images de base documentées.

## Liens

- Fiche pods.md (resources, QoS)
- Fiche 08-cluster-ops/autoscaling.md (VPA en mode recommandation)
- Fiche 07-observabilite/metrics-monitoring.md (PromQL mémoire)
- Runbook crashloopbackoff.md (les OOMKilled produisent des CrashLoopBackOff)
- https://kubernetes.io/docs/concepts/configuration/manage-resources-containers/
