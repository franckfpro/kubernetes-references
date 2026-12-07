# Jobs et CronJobs

## Contexte

Un Job exécute un ou plusieurs Pods jusqu'à achèvement garanti : tant que le travail n'a pas réussi, le contrôleur relance les Pods. Un CronJob déclenche des Jobs selon un planning cron. Ils servent aux traitements par lot, migrations, sauvegardes et tâches périodiques, à la différence des Deployments qui garantissent un service permanent.

## Job

```yaml
apiVersion: batch/v1
kind: Job
metadata:
  name: import-donnees
spec:
  completions: 5                  # nombre total de Pods devant réussir
  parallelism: 2                  # Pods exécutés en parallèle
  backoffLimit: 4                 # relances avant de déclarer le Job échoué
  activeDeadlineSeconds: 3600     # durée de vie maximale, échec si dépassé
  ttlSecondsAfterFinished: 86400  # suppression automatique 24 h après la fin
  completionMode: Indexed         # option : index 0..N-1 injecté dans JOB_COMPLETION_INDEX
  template:
    spec:
      restartPolicy: Never        # obligatoire : Never ou OnFailure, jamais Always
      containers:
        - name: import
          image: registry.example.com/import-tool:1.4.0
          args: ["--source", "s3://bucket/export.csv"]
          resources:
            requests:
              memory: "512Mi"
              cpu: "500m"
            limits:
              memory: "1Gi"
```

Champs déterminants :

- `completions` et `parallelism` : orchestrant un lot, par exemple 10 fichiers traités 3 par 3. Omettre `completions` : un seul Pod suffit.
- `backoffLimit` : nombre de redémarrages tolérés. Au-delà, le Job passe en `Failed` et ne relance plus.
- `activeDeadlineSeconds` : interrupteur global, prioritaire sur le backoff. À régler pour éviter un Job bloqué qui consomme des ressources indéfiniment.
- `ttlSecondsAfterFinished` : le nettoyage des Pods finis. Sans lui, les Pods `Completed` s'accumulent dans `kubectl get pods`. Kubernetes ne purge pas les Jobs tout seul.
- `completionMode: Indexed` : chaque Pod reçoit un index unique via la variable d'environnement `JOB_COMPLETION_INDEX`, pratique pour du sharding.

`restartPolicy` au niveau du Pod : `Never` laisse les logs du conteneur échoué consultables via `--previous` ; `OnFailure` redémarre le conteneur dans le même Pod, les logs précédents sont perdus. `Never` est le choix par défaut pour le diagnostic.

## CronJob

```yaml
apiVersion: batch/v1
kind: CronJob
metadata:
  name: sauvegarde-db
spec:
  schedule: "30 2 * * *"          # standard cron : min heure jour mois jour-semaine
  timeZone: "Europe/Paris"        # stable depuis Kubernetes 1.27
  concurrencyPolicy: Forbid       # Forbid (défaut Replace) ou Allow
  startingDeadlineSeconds: 300    # ne pas rattraper une exécution manquée de plus de 5 min
  successfulJobsHistoryLimit: 3   # Jobs réussis conservés
  failedJobsHistoryLimit: 3       # Jobs échoués conservés
  suspend: false                  # true : planning en pause, pas de suppression du CronJob
  jobTemplate:
    spec:
      backoffLimit: 2
      activeDeadlineSeconds: 1800
      template:
        spec:
          restartPolicy: Never
          containers:
            - name: dump
              image: postgres:16
              command: ["pg_dump", "-h", "db", "-f", "/backup/dump.sql", "mabase"]
              volumeMounts:
                - name: backup
                  mountPath: /backup
          volumes:
            - name: backup
              persistentVolumeClaim:
                claimName: backup-pvc
```

Politiques de concurrence :

- `Allow` : plusieurs Jobs tournent en parallèle si le précédent traîne.
- `Forbid` : le nouveau Job est sauté tant que le précédent tourne (cas des sauvegardes).
- `Replace` : le Job en cours est annulé et remplacé.

Le planning est évalué en UTC par défaut. Sans le champ `timeZone` (Kubernetes >= 1.27), une tâche prévue à 2 h 30 locale tourne à 0 h 30 ou 1 h 30 selon l'heure d'été : source classique d'incidents silencieux.

## Commandes utiles

```bash
# Suivre les Jobs
kubectl get jobs
kubectl get jobs -o wide
kubectl describe job import-donnees        # événements : relances, raisons d'échec

# Suivre les CronJobs et leur planning
kubectl get cronjobs
kubectl get cronjob sauvegarde-db -o jsonpath='{.spec.schedule}'

# Lancer un Job immédiatement depuis un CronJob existant
kubectl create job manuel-test --from=cronjob/sauvegarde-db

# Déclencher un Job ad hoc
kubectl create job ponctuel --image=busybox -- sh -c "date"
kubectl create job import --image=import-tool:1.4.0 -- /app/run.sh --dry-run

# Reprendre ou mettre en pause un planning
kubectl patch cronjob sauvegarde-db -p '{"spec":{"suspend"\:true}}'
kubectl patch cronjob sauvegarde-db -p '{"spec":{"suspend"\:false}}'

# Nettoyer
kubectl delete job import-donnees
kubectl delete jobs -l app=import --field-selector=status.successful=1
kubectl patch cronjob sauvegarde-db -p '{"spec":{"successfulJobsHistoryLimit":1}}'

# Diagnostic
kubectl logs job/import-donnees --all-pods
kubectl logs import-donnees-abcd7 --previous
```

## Rétrocompatibilité

`batch/v1beta1` est supprimé depuis Kubernetes 1.25 : tout CronJob doit être en `batch/v1`. Les champs ont changé d'emplacement (`jobTemplate.spec` au lieu de `jobTemplate`), mais la sémantique du planning est identique.

## Pièges courants

- CronJob sans `timeZone` : le planning s'exécute en UTC. La bascule heure d'été décale toutes les tâches d'une heure.
- Un CronJob toutes les minutes dont le traitement dure 2 minutes avec `concurrencyPolicy: Allow` empile les Jobs : préférer `Forbid` et surveiller les exécutions sautées.
- `startingDeadlineSeconds` non défini : une exécution manquée (control plane redémarré, scheduler indisponible) est rattrapée plus tard, parfois en rafale. Le définir explicite si un rattrapage n'est pas souhaité.
- Oublier `ttlSecondsAfterFinished` : accumulation de Jobs et Pods finis dans le namespace, avec gonflement d'etcd.
- Un Job dont le conteneur réussit mais dont le travail applicatif a échoué (code de sortie 0) est compté comme réussi : le tooling applicatif doit retourner un code de sortie correct.
- Les Pods finis d'un Job supprimé via `ttlSecondsAfterFinished` perdent leurs logs : exporter les logs applicatifs vers un système centralisé, pas vers stdout seul.
- `restartPolicy: Always` est rejeté sur les Pods de Job : l'erreur est détectée à la création, mais elle surprend souvent lors de la conversion d'un manifest de Deployment.
- Une période de planning courte (ex : `* * * * *`) avec un scheduler occupé peut manquer des déclenchements sans erreur visible : `kubectl get cronjobs` montre `LAST SCHEDULE`, à surveiller.

## Références

- https://kubernetes.io/docs/concepts/workloads/controllers/job/
- https://kubernetes.io/docs/concepts/workloads/controllers/cron-jobs/
- https://kubernetes.io/docs/tasks/job/automated-tasks-with-cron-jobs/
