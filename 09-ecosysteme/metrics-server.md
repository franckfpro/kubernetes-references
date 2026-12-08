# metrics-server

## Contexte

Composant léger de cluster qui collecte les métriques de ressources (CPU, mémoire) des Pods et nodes depuis le kubelet, les agrège, et les expose via l'API Metrics (`metrics.k8s.io`). Il alimente `kubectl top` et le HorizontalPodAutoscaler basé sur CPU et mémoire. Ce n'est pas un système de monitoring : pas d'historique, pas de dashboard, uniquement les valeurs récentes (dernier scrap, fenêtre de quelques minutes).

## Ce que le metrics-server fait et ne fait pas

| Fait | Ne fait pas |
|---|---|
| CPU et mémoire des Pods et nodes | Historique des métriques |
| Source de `kubectl top` | Alertes, dashboards |
| Source des HPA Resource | Métriques applicatives custom |
| Agriculture légère (un seul Deployment) | Métriques du control plane |

Le monitoring complet (Prometheus) reste nécessaire pour l'observabilité : le metrics-server ne le remplace pas, il le complète en fournissant les données de scheduling et d'autoscaling.

## Installation

```bash
# Déploiement officiel
kubectl apply -f https://github.com/kubernetes-sigs/metrics-server/releases/latest/download/components.yaml

# Vérifier
kubectl get deployment metrics-server -n kube-system
kubectl get apiservice v1beta1.metrics.k8s.io
# AVAILABLE doit être True
```

### Le correctif TLS le plus courant

Le kubelet présente des certificats auto-signés sur la plupart des clusters de dev (kind, minikube, kubeadm par défaut). Le metrics-server refuse la connexion par défaut :

```bash
kubectl patch deployment metrics-server -n kube-system --type=json \
  -p='[{"op":"add","path":"/spec/template/spec/containers/0/args/-","value":"--kubelet-insecure-tls"}]'
```

Sur un cluster de production, la bonne méthode est de fournir une CA reconnue par le metrics-server (`--kubelet-certificate-authority`) ou de configurer le kubelet pour présenter des certificats signés par une CA de cluster. `--kubelet-insecure-tls` n'a sa place qu'en labo.

## Vérification et usage

```bash
# L'API Metrics est-elle disponible ?
kubectl get apiservice v1beta1.metrics.k8s.io
kubectl get --raw /apis/metrics.k8s.io/v1beta1 | head

# Top nodes et Pods
kubectl top nodes
kubectl top pods -A
kubectl top pods --containers
kubectl top pods --sort-by=memory
kubectl top pod mon-pod --containers
kubectl top node <node>

# Consommation par namespace
kubectl top pods -n production
kubectl top pods -n production --sort-by=cpu

# Vérifier que le HPA lit bien les métriques
kubectl describe hpa mon-app    # condition ScalingActive, valeurs current/target
```

## Fonctionnement interne

- Le metrics-server scrappe le summary API de chaque kubelet (`/stats/summary`) toutes les 60 s par défaut.
- Il expose les valeurs agrégées via un APIService (`v1beta1.metrics.k8s.io`), servi par l'aggregation layer du serveur API.
- Le kubelet lui-même mesure via cAdvisor : une métrique fausse au niveau conteneur remonte depuis cette source.

```bash
# Vérifier directement la source (kubelet)
kubectl get --raw "/api/v1/nodes/<node>/proxy/stats/summary" | jq '.node'
```

## Diagnostic

```bash
# Symptôme n°1 : "error: Metrics API not available"
kubectl get apiservice v1beta1.metrics.k8s.io    # AVAILABLE False ?
kubectl describe apiservice v1beta1.metrics.k8s.io
kubectl logs -n kube-system deploy/metrics-server | tail -20

# Symptôme : valeurs vides ou erreurs TLS
kubectl logs -n kube-system deploy/metrics-server | grep -iE 'tls|x509'

# Symptôme : valeurs absentes sur certains nodes seulement
# vérifier que le Pod metrics-server peut joindre le kubelet de tous les nodes
kubectl get pods -n kube-system -o wide -l k8s-app=metrics-server
```

Causes fréquentes de `Metrics API not available` : metrics-server non déployé, certificat kubelet non fiable (patch TLS ci-dessus), politique réseau qui bloque le port 10250, aggregation layer désactivée sur le serveur API.

## Version et compatibilité

Le metrics-server suit les versions de Kubernetes de près : avant chaque upgrade de cluster (voir la fiche upgrades.md), vérifier la matrice de compatibilité du metrics-server et mettre à jour la version déployée si nécessaire. Un metrics-server trop ancien pour l'apiserver provoque un APIService `AVAILABLE: False` sans message explicite côté kubectl.

## Pièges courants

- Croire que `kubectl top` fonctionne par défaut : sur kubeadm et kind, le metrics-server n'est pas installé. Le déployer explicitement.
- Utiliser `--kubelet-insecure-tls` en production : la communication metrics-server vers kubelet devient falsifiable. Réserver au labo, avec la configuration CA en production.
- Le HPA ne scale pas alors que le Pod consomme beaucoup : le metrics-server est cassé, pas la politique de scaling. Vérifier `kubectl describe hpa` (métrique `unknown`) avant de modifier les cibles.
- Métriques fausses après un `kubectl top` immédiatement post-création : le premier scrap se fait après un délai (quelques dizaines de secondes). Les valeurs apparaissent progressivement.
- Limite de mémoire du Pod metrics-server trop basse sur les gros clusters : le Pod est OOMKillé en boucle, l'API Metrics devient indisponible. Augmenter les requests et limits selon la taille du cluster (documentation officielle).
- Confondre les valeurs du metrics-server et celles de Prometheus : la fenêtre de mesure et la définition de la mémoire (working set) diffèrent. Les chiffres proches mais non identiques sont normaux.
- Politique réseau qui filtre le port 10250 du kubelet depuis le Pod metrics-server : l'APIService reste disponible mais les métriques sont vides pour les nodes concernés.

## Références

- https://github.com/kubernetes-sigs/metrics-server
- https://kubernetes.io/docs/tasks/debug/debug-cluster/resource-metrics-pipeline/
- https://kubernetes.io/docs/reference/instrumentation/metrics/
