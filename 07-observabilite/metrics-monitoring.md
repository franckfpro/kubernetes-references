# Métriques et monitoring

## Contexte

Deux couches distinctes à ne pas confondre : les métriques de ressources (CPU, mémoire, consommées et demandées, exposées par le metrics-server et utilisées par kubectl top et l'autoscaling) et le monitoring complet (Prometheus collecte, stocke et alerte sur des métriques applicatives et système via des exporters). La première répond à "combien consomme ce Pod", la seconde à "pourquoi et depuis quand".

## metrics-server

Composant léger qui agrège les métriques du kubelet (via cAdvisor) pour les exposer dans l'API Metrics. Indispensable à `kubectl top` et au HorizontalPodAutoscaler basé CPU/mémoire. Pas d'historique, pas de dashboard : uniquement les valeurs récentes.

```bash
# Installation
kubectl apply -f https://github.com/kubernetes-sigs/metrics-server/releases/latest/download/components.yaml

# Vérifier
kubectl get deployment metrics-server -n kube-system
kubectl top nodes
kubectl top pods -A
kubectl top pods --containers --sort-by=memory
```

Sur les clusters avec certificats auto-signés (kind, minikube), le metrics-server a besoin d'un correctif TLS :

```bash
kubectl patch deployment metrics-server -n kube-system --type=json \
  -p='[{"op":"add","path":"/spec/template/spec/containers/0/args/-","value":"--kubelet-insecure-tls"}]'
```

## Prometheus et l'écosystème

### Architecture

```text
                    ┌── Prométhée : scrap (pull), stockage TSDB, règles, alertes
kubelet/cAdvisor ───┤
Node exporter ──────┤   métriques système des nodes
kube-state-metrics ─┤   état des objets (deployments, pods, PVC)
Exporters applicatifs    : /metrics exposés par les applications
   ▼
Alertmanager (routage des alertes)  +  Grafana (dashboards)
```

- kubelet et cAdvisor : métriques de conteneurs, collectées par Prometheus directement.
- node-exporter : DaemonSet, CPU/mémoire/disque/réseau du node.
- kube-state-metrics : traduit l'état des objets Kubernetes en métriques (replicas désirés vs disponibles, PVC pending, Jobs échoués).
- Les applications exposent elles-mêmes leurs métriques sur un endpoint `/metrics` au format Prometheus.

### Installation type (kube-prometheus-stack)

```bash
helm repo add prometheus-community https://prometheus-community.github.io/helm-charts
helm install monitoring prometheus-community/kube-prometheus-stack \
  -n monitoring --create-namespace \
  -f values.yaml    # Grafana, Prometheus, Alertmanager, node-exporter, kube-state-metrics
```

### Découverte des cibles : ServiceMonitor

Le Prometheus Operator découvre les applications à scraper via des CRD :

```yaml
apiVersion: monitoring.coreos.com/v1
kind: ServiceMonitor
metadata:
  name: mon-app
  namespace: production
  labels:
    release: monitoring      # label que le Prometheus surveille
spec:
  selector:
    matchLabels:
      app: mon-app
  endpoints:
    - port: http
      path: /metrics
      interval: 30s
```

Sans ServiceMonitor (ou annotations `prometheus.io/scrape: "true"` selon la configuration), l'application n'est jamais scrapée : c'est la cause n°1 d'une cible absente des dashboards.

## PromQL : requêtes courantes

```promql
# CPU d'un Pod (vCores)
sum(rate(container_cpu_usage_seconds_total{namespace="production", pod=~"mon-app-.*"}[5m]))

# Mémoire utilisée d'un Pod
sum(container_memory_working_set_bytes{namespace="production", pod=~"mon-app-.*"})

# vs requests du Deployment (base des alertes de saturation)
sum(kube_pod_container_resource_requests{namespace="production", pod=~"mon-app-.*", resource="memory"})

# Réplicas désirés vs disponibles (kube-state-metrics)
kube_deployment_spec_replicas{deployment="mon-app"}
- kube_deployment_status_replicas_available{deployment="mon-app"}

# Pods non prêts
kube_pod_status_ready{condition="false", namespace="production"}

# PVC sous pression (remplissage > 85 %)
kubelet_volume_stats_used_bytes / kubelet_volume_stats_capacity_bytes > 0.85

# Redémarrages de conteneurs (fenêtre 1 h)
increase(kube_pod_container_status_restarts_total[1h]) > 3

# Jobs échoués
kube_job_status_failed > 0

# Erreurs HTTP applicatives (métriques de l'application)
sum(rate(http_requests_total{status=~"5.."}[5m])) by (service)
```

## Alertes

Les règles Prometheus définissent les conditions, Alertmanager route et déduplique :

```yaml
apiVersion: monitoring.coreos.com/v1
kind: PrometheusRule
metadata:
  name: mon-app-alerts
  namespace: monitoring
spec:
  groups:
    - name: mon-app
      rules:
        - alert: MonAppDown
          expr: up{job="mon-app"} == 0
          for: 2m
          labels:
            severity: critical
          annotations:
            summary: "mon-app injoignable depuis 2 min"
        - alert: MonAppHighMemory
          expr: sum(container_memory_working_set_bytes{pod=~"mon-app-.*"})
                / sum(kube_pod_container_resource_requests{pod=~"mon-app-.*", resource="memory"}) > 0.9
          for: 15m
          labels:
            severity: warning
```

Principes d'alerting : alerter sur les symptômes visibles par l'utilisateur (latence, erreurs, disponibilité), pas sur chaque cause possible. Une alerte qui ne requiert aucune action est une alerte à supprimer.

## Commandes utiles

```bash
# Vérifier la chaîne de monitoring
kubectl get pods -n monitoring
kubectl get servicemonitor -A
kubectl get prometheusrule -A
kubectl get prometheus -n monitoring -o wide

# Port-forward vers Grafana et Prometheus
kubectl port-forward -n monitoring svc/monitoring-grafana 3000:80
kubectl port-forward -n monitoring svc/monitoring-kube-prometheus-prometheus 9090:9090

# Vérifier que Prometheus scrube une cible (dans l'UI : Status > Targets)
# En CLI :
kubectl get servicemonitor mon-app -n production -o yaml

# Métriques brutes d'une application
kubectl port-forward deploy/mon-app 9091:9090
curl -s localhost:9091/metrics | head -30

# Capacité du cluster
kubectl describe nodes | grep -A 5 "Allocated resources"
```

## Bien nommer ses métriques applicatives

Format Prometheus : `nom_sous_nom_unite`. Contreparties utiles :

- Compteurs : `http_requests_total` (toujours `_total`, jamais décroissant).
- Gauges : `queue_depth`, `active_connections`.
- Histogrammes : `http_request_duration_seconds` (base des percentiles p95/p99).
- Toujours avec des labels de basse cardinalité (`method`, `status`), jamais d'identifiants d'utilisateur ou d'ID de requête en label : le stockage explose.

## Pièges courants

- `kubectl top` retourne `error: Metrics API not available` : metrics-server absent ou cassé. Le déployer avant de chercher ailleurs.
- Métriques de mémoire : `container_memory_usage_bytes` inclut le cache inactif ; `container_memory_working_set_bytes` est ce que l'OOMKill prend en compte. Surveiller le second.
- Une application scrappée mais absente des dashboards : le ServiceMonitor n'a pas le label `release` attendu, ou le Service n'expose pas le port nommé. Vérifier Status > Targets dans l'UI Prometheus.
- Les annotations de scraping (`prometheus.io/scrape`) ne fonctionnent qu'avec une configuration de découverte par annotations : ne pas mélanger les deux approches sans le savoir.
- Cardinalité explosive : un label `user_id` sur un compteur crée des millions de séries et ralentit Prometheus pour tout le cluster. Les labels décrivent des classes, pas des instances.
- `rate()` sur une fenêtre trop courte (1 m) donne des graphiques hachés : utiliser 5 m ou plus pour les compteurs.
- Alertes sans `for:` : elles se déclenchent sur un pic d'une seconde et saturent. Toujours fixer une durée minimale de confirmation.
- kube-state-metrics n'expose pas de métriques de consommation : il décrit l'état des objets. Ne pas chercher la mémoire d'un Pod chez lui, c'est le rôle du kubelet/cAdvisor.
- Sur un cluster managé, certaines métriques du control plane (etcd, scheduler) ne sont pas accessibles : couvertes par le fournisseur, à ne pas recréer.

## Références

- https://kubernetes.io/docs/tasks/debug/debug-cluster/resource-metrics-pipeline/
- https://prometheus.io/docs/prometheus/latest/querying/basics/
- https://github.com/prometheus-community/helm-charts/tree/main/charts/kube-prometheus-stack
- https://github.com/kubernetes/kube-state-metrics
