# Prometheus et Grafana

## Contexte

Prometheus collecte et stocke des métriques au format pull, Grafana les rend lisibles. La fiche 07-observabilite/metrics-monitoring.md couvre la mise en place dans Kubernetes ; celle-ci couvre les outils eux-mêmes : modèle de données, requêtes PromQL, règles, Alertmanager, et pratiques Grafana. À lire après avoir déployé la stack.

## Modèle de données Prometheus

Une métrique est une série temporelle identifiée par un nom et des labels :

```text
http_requests_total{service="api", method="GET", status="200"}  15234 @ timestamp
```

Trois types à connaître :

| Type | Comportement | Usage |
|---|---|---|
| Counter | Ne décroît que lors d'un restart | Requêtes, erreurs, octets traités |
| Gauge | Valeur instantanée, monte et descend | Connexions actives, taille de file, mémoire |
| Histogram | Buckets cumulés | Latences, tailles (base des p95/p99) |

Conventions de nommage : `_total` pour les compteurs, `_seconds` ou `_bytes` pour les unités, base en snake_case. Une métrique sans unité dans son nom est une future source de confusion.

## PromQL : la grammaire utile

```promql
# Rate d'un compteur (fenêtre glissante de 5 min)
rate(http_requests_total[5m])

# Somme par service et méthode
sum(rate(http_requests_total[5m])) by (service, method)

# Ratio d'erreurs (pourcentage)
sum(rate(http_requests_total{status=~"5.."}[5m])) by (service)
/ sum(rate(http_requests_total[5m])) by (service) * 100

# p95 de latence depuis un histogramme
histogram_quantile(0.95, sum(rate(http_request_duration_seconds_bucket[5m])) by (le, service))

# Valeur par instance avec join sur les métadonnées Kubernetes
sum(container_memory_working_set_bytes{namespace="production"}) by (pod)
  * on(pod) group_left(app) kube_pod_labels{namespace="production"}

# Comparaison temporelle (vs hier à la même heure)
metric offset 1d

# Absence de série (service tombé)
absent(up{job="mon-app"})
```

Règles de lecture : `rate()` pour les compteurs (jamais la valeur brute), `sum() by ()` pour agréger, `[5m]` comme fenêtre par défaut (1 m donne des graphiques hachés). Les fonctions `increase()`, `avg_over_time()`, `predict_linear()` (tendance, par exemple remplissage d'un disque) complètent la palette.

## Règles : recording et alerting

Les recording rules précalculent des requêtes coûteuses ; les alerting rules déclenchent des alertes.

```yaml
groups:
  - name: mon-app.rules
    interval: 30s
    rules:
      # Recording rule : la requête devient une métrique rapide à requêter
      - record: service:http_error_rate:ratio_rate5m
        expr: |
          sum(rate(http_requests_total{status=~"5.."}[5m])) by (service)
          / sum(rate(http_requests_total[5m])) by (service)

      - alert: HighErrorRate
        expr: service:http_error_rate:ratio_rate5m > 0.05
        for: 5m
        labels:
          severity: warning
          team: monapp
        annotations:
          summary: "Erreurs 5xx > 5 % sur {{ $labels.service }}"
          description: "Taux actuel : {{ $value | humanizePercentage }}"
```

Le champ `for` évite les alertes sur les pics d'une seconde. Les annotations interpolent les labels et `$value`.

## Alertmanager

Reçoit les alertes de Prometheus, les groupe, les déduplique et les route :

```yaml
route:
  receiver: slack-default
  group_by: [alertname, service]
  group_wait: 30s
  group_interval: 5m
  repeat_interval: 4h
  routes:
    - matchers:
        - severity="critical"
      receiver: pagerduty-oncall
    - matchers:
        - team="monapp"
      receiver: slack-monapp

receivers:
  - name: slack-monapp
    slack_configs:
      - api_url_file: /etc/alertmanager/slack-webhook
        channel: "#alerts-monapp"
        send_resolved: true
```

Bons réflexes : toujours `send_resolved: true` (l'alerte qui se résout est une information), `group_by` pour ne pas inonder, un routage par équipe et par sévérité. Le silence (`amtool silence add` ou UI) est l'outil de maintenance, la suppression de règle n'en est pas un.

## Grafana

### Datasources et provisioning

Les datasources et dashboards se provisionnent par ConfigMaps (sidecar de kube-prometheus-stack) :

```yaml
apiVersion: v1
kind: ConfigMap
metadata:
  name: grafana-datasource-prometheus
  namespace: monitoring
  labels:
    grafana_datasource: "1"
data:
  datasource.yaml: |
    apiVersion: 1
    datasources:
      - name: Prometheus
        type: prometheus
        url: http://monitoring-kube-prometheus-prometheus:9090
        isDefault: true
        jsonData:
          timeInterval: 30s
```

Le label `grafana_datasource: "1"` (ou `grafana_dashboard: "1"` pour les dashboards) déclenche le chargement par le sidecar. Les dashboards vivent donc dans Git, versionnés comme le reste.

### Construction de dashboards

- Une rangée par sujet (saturation, erreurs, latence), du général au particulier.
- Les variables (templating) évitent de dupliquer les dashboards par environnement : `$namespace`, `$service`, sélectionnables en haut du dashboard.
- Time range par défaut : 6 h ou 24 h selon le sujet, jamais 5 min (les incidents durent plus longtemps).
- Chaque panneau porte son unité (seconds, bytes, percent) : sans unité, un graphique de mémoire en octets est illisible.
- Les annotations automatiques (déploiements, incidents) rendent les corrélations visibles : kube-state-metrics fournit les événements de rollout via des règles dédiées.

## Rétention et montée en charge

```yaml
# Valeurs typiques du chart kube-prometheus-stack
prometheus:
  prometheusSpec:
    retention: 15d
    retentionSize: 50GB
    resources:
      requests:
        memory: 4Gi
        cpu: "1"
    scrapeInterval: 30s
    evaluationInterval: 30s
```

Limites d'un Prometheus isolé : un seul process, stockage local, une seule réplique. Les extensions pour la haute disponibilité et le long terme :

| Outil | Rôle |
|---|---|
| Prometheus × 2 (HA) | Deux instances qui scrapent tout, déduplication à la lecture |
| Thanos | Store long terme (object storage), vue globale, compaction |
| Mimir / Cortex | Alternatives multi-tenant, stockage objet |
| VictoriaMetrics | Alternative au stockage TSDB, moins gourmande |

En deçà de quelques millions de séries, deux répliques Prometheus avec une rétention de 15 jours suffisent largement.

## Exporters utiles

| Exporter | Ce qu'il expose |
|---|---|
| node-exporter | CPU, mémoire, disque, réseau des nodes |
| kube-state-metrics | État des objets (replicas, PVC, Jobs) |
| blackbox-exporter | Disponibilité HTTP/TCP/ICMP depuis l'extérieur |
| postgres-exporter, mysql-exporter | Métriques de bases de données |
| redis-exporter | Métriques Redis |
| cloudcost-exporter, kubecost | Coûts par namespace et workload |

Le blackbox-exporter mérite une place dans toute stack : il teste ce que voient les utilisateurs, pas ce que voient les Pods.

## Commandes utiles

```bash
# Vérifier la santé de Prometheus
kubectl port-forward -n monitoring svc/monitoring-kube-prometheus-prometheus 9090:9090
curl -s localhost:9090/-/healthy
curl -s localhost:9090/api/v1/targets | jq '.data.activeTargets[] | {job: .labels.job, health, error}'

# Tester une requête sans Grafana
curl -s 'localhost:9090/api/v1/query?query=up' | jq '.data.result[] | {metric, value}'

# Vérifier les règles
curl -s localhost:9090/api/v1/rules | jq '.data.groups[].rules[] | {name: .name, health: .health, lastError}'

# Alertmanager : silences en CLI
kubectl port-forward -n monitoring svc/monitoring-kube-prometheus-alertmanager 9093:9093
amtool --alertmanager.url=http://localhost:9093 silence add alertname="HighErrorRate" -d 2h -c "maintenance"

# Recharger la configuration sans redémarrer
curl -X POST localhost:9090/-/reload    # si --web.enable-lifecycle
```

## Pièges courants

- `rate()` sur un compteur remis à zéro lors d'un restart : Prometheus gère les resets, mais sur des fenêtres trop courtes le taux apparaît haché. 5 m minimum.
- Labels de haute cardinalité (`user_id`, `pod` sur des métriques applicatives globales) : le nombre de séries explose, la mémoire de Prometheus aussi. Les labels décrivent des classes, pas des instances individuelles.
- Des alertes sans `for` : déclenchement sur des pics d'une seconde, bruit garanti. Toujours fixer une durée de confirmation.
- Une alerte critique sans `repeat_interval` maîtrisé : toutes les 4 h par défaut, ce qui est acceptable ; toutes les minutes, ce qui détruit l'attention. Régler `repeat_interval` par sévérité.
- Le scrape d'une cible qui ne répond pas est marqué `down` sans alerte si `absent(up{job=...})` n'est pas prévu : une cible disparue du discovery ne déclenche rien. Surveiller `up == 0` et `absent()`.
- Histogrammes mal dimensionnés (buckets trop larges) : le p95 calculé tombe dans le dernier bucket, la latence réelle est sous-estimée. Utiliser les buckets par défaut ou les ajuster sur la distribution réelle.
- Des dashboards copiés à la main dans Grafana : perdus à la mise à jour de la stack, impossibles à relire. Les provisionner par ConfigMap ou les exporter dans Git.
- La rétention trop longue sur un seul Prometheus : la mémoire et le disque suivent. La rétention longue passe par Thanos ou Mimir, pas par `retention: 365d`.
- Modifying les dashboards du chart kube-prometheus-stack à la main : ils sont écrasés à la prochaine mise à jour. Les dupliquer en dashboards provisionnés.

## Références

- https://prometheus.io/docs/prometheus/latest/querying/basics/
- https://prometheus.io/docs/practices/naming/
- https://prometheus.io/docs/alerting/latest/overview/
- https://grafana.com/docs/grafana/latest/dashboards/
- https://prometheus-operator.dev/
