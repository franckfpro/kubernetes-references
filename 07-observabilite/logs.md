# Logs

## Contexte

Kubernetes ne centralise pas les logs : le kubelet écrit le stdout et stderr des conteneurs dans des fichiers sur le node, et les log des autres usages (nœuds, control plane) suivent des conventions différentes. La commande kubectl logs lit ces fichiers localement ; une plateforme d'agrégation (Loki, ELK, Fluent Bit) est nécessaire pour garder un historique exploitable.

## Où sont les logs

```text
stdout/stderr du conteneur
   │ écrit par le runtime (containerd)
   ▼
/var/log/pods/<namespace>_<pod>_<uid>/<container>/0.log
   │
   ├─ kubectl logs <pod>            (lecture via le kubelet)
   └─ Fluent Bit / DaemonSet        (collecte vers Loki, ELK, etc.)
```

Rotation côté kubelet : les fichiers sont tournés (taille par défaut 10 Mo, 5 fichiers max, configurable). Une fois tournés et au-delà de la limite, les anciens logs sont perdus côté node : c'est la raison première d'une collecte centralisée.

## kubectl logs : l'essentiel

```bash
# Logs d'un Pod
kubectl logs mon-pod
kubectl logs -f mon-pod                    # suivre en continu (tail -f)
kubectl logs --tail=100 mon-pod            # 100 dernières lignes
kubectl logs --since=1h mon-pod            # fenêtre temporelle
kubectl logs --since-time=2026-12-07T06:00:00Z mon-pod
kubectl logs --timestamps mon-pod          # horodatage de chaque ligne
kubectl logs --limit-bytes=10M mon-pod     # éviter un dump géant

# Multi-conteneurs
kubectl logs mon-pod -c web                # conteneur précis
kubectl logs mon-pod --all-containers
kubectl logs mon-pod -c web --previous     # logs du conteneur qui vient de crasher

# Par sélection
kubectl logs -l app=mon-app --all-pods --prefix --timestamps
kubectl logs deploy/mon-app                # logs d'un Pod du Deployment
kubectl logs job/import-donnees --all-pods

# Sources diverses
kubectl logs -n kube-system kube-proxy-abcd
kubectl logs -n ingress-nginx deploy/ingress-nginx-controller -f   # logs du contrôleur Ingress
```

`--previous` est l'outil n°1 du CrashLoopBackOff : il montre pourquoi le conteneur précédent est mort, quand le conteneur courant redémarre en boucle.

## Logs côté node

En cas de kubelet indisponible ou de Pod introuvable, les fichiers restent lisibles sur le node :

```bash
# Depuis un node (via SSH ou minikube ssh / docker exec pour kind)
ls /var/log/pods/
tail -50 /var/log/pods/production_mon-pod_<uid>/web/0.log
ls /var/log/containers/                    # liens symboliques vers /var/log/pods/
```

Les DaemonSets de collecte (Fluent Bit) lisent exactement ces chemins.

## Logs applicatifs : ce qui fait la différence

### Sortie sur stdout, format structuré

La convention Kubernetes : tout sur stdout/stderr, une ligne par entrée, format JSON. Les logs dans des fichiers internes au conteneur sont perdus dès la recréation et échappent à la collecte.

```json
{"ts":"2026-12-07T07:12:33Z","level":"error","msg":"db timeout","pod":"web-7d9f","trace_id":"abc123","status":504}
```

Champs qui rendent les logs exploitables en agrégation : `ts` ISO 8601 en UTC, `level`, `msg`, identifiants de corrélation (`trace_id`, `request_id`), contexte Kubernetes (Pod, namespace) ajouté par l'agent de collecte.

### Corrélation avec les métadonnées

L'agent de collecte enrichit chaque ligne avec le namespace, le Pod, les labels. Dans Loki ou ELK, on filtre ensuite par label d'application sans toucher au contenu du log : d'où l'importance des labels bien posés sur les Pods.

## Pile de collecte type

```text
Fluent Bit (DaemonSet, un Pod par node)
   │ lit /var/log/containers/*.log, enrichit (k8s metadata)
   ▼
Loki (stockage, index par labels)
   ▼
Grafana (requêtes LogQL, dashboards, alertes)
```

```bash
# Vérifier la collecte
kubectl get ds -n monitoring fluent-bit
kubectl logs -n monitoring ds/fluent-bit | tail -20

# Requête Loki type (LogQL)
# {namespace="production", app="mon-app"} | json | level="error" | line_format "{{.msg}}"
```

Alternative : Elastic (Filebeat/Fluentd vers Elasticsearch), ou des solutions SaaS. Le choix importe moins que la règle : collecte automatique de tous les namespaces, y compris `kube-system`.

## Commandes utiles

```bash
# Debug d'un Pod qui redémarre : contraster les deux vies
kubectl logs mon-pod --previous | tail -30
kubectl logs mon-pod | head -30

# Retrouver les Pod morts (Jobs, Pod terminés)
kubectl get pods --field-selector=status.phase=Succeeded
kubectl logs <pod-fini>                    # tant que le Pod existe, logs lisibles

# Suivre les événements en parallèle des logs
kubectl get events --sort-by=.metadata.creationTimestamp -w

# Vérifier la rotation
kubectl get --raw "/api/v1/nodes/<node>/proxy/configz" | grep containerLogMax
```

## Pièges courants

- Les logs d'un Pod supprimé sont perdus : sans agrégation centralisée, il ne reste rien d'un incident passé. Déployer la collecte avant le premier vrai incident.
- `kubectl logs` sans `--previous` sur un Pod en CrashLoopBackOff ne montre que la vie courante du conteneur en cours : la cause de la mort est dans la vie précédente.
- Une application qui loggue dans un fichier interne (`/var/log/app.log`) au lieu de stdout : invisible pour kubectl logs et pour la collecte. Rediriger ou faire tourner un sidecar qui lit ce fichier.
- Horodatages dans plusieurs fuseaux : forcer l'UTC partout (application et collecte), sinon les corrélations d'incident deviennent fausses d'une heure.
- Logs verbeux au niveau DEBUG en production : ils remplissent la rotation du node en minutes et noient les logs utiles. Le niveau se règle par ConfigMap, jamais compilé en dur.
- Une ligne de log multiligne (stack trace Java, Python) : les collecteurs la découpent en lignes indépendantes sauf configuration du parser multiligne. À régler dans Fluent Bit/Filebeat.
- `kubectl logs` sur un Pod avec beaucoup de réplicas ne montre qu'un Pod : utiliser `--all-pods` avec le sélecteur de labels pour avoir la vue complète.
- Les logs du control plane (kube-apiserver, scheduler) ne sont pas dans `/var/log/pods` : ils dépendent de l'installation (systemd, fichiers statiques, managé chez le fournisseur cloud).

## Références

- https://kubernetes.io/docs/concepts/cluster-administration/logging/
- https://grafana.com/docs/loki/latest/
- https://fluentbit.io/kubernetes/
