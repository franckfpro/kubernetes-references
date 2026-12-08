# Services

## Contexte

Les Pods sont éphémères et leur IP change à chaque recréation. Un Service fournit une adresse stable (IP virtuelle et nom DNS) devant un ensemble de Pods sélectionnés par labels, avec répartition de charge intégrée. C'est la brique d'abstraction du trafic interne au cluster.

## Les types de Service

### ClusterIP (défaut)

IP virtuelle interne, joignable uniquement depuis le cluster. Le Service possède aussi un nom DNS : `<service>.<namespace>.svc.cluster.local`, accessible sous forme courte depuis le même namespace.

```yaml
apiVersion: v1
kind: Service
metadata:
  name: api-svc
  namespace: production
spec:
  type: ClusterIP
  selector:
    app: api
  ports:
    - name: http              # nom utile pour les NetworkPolicies et la Gateway API
      port: 80                # port exposé par le Service
      targetPort: http        # port du conteneur : nom du containerPort ou numéro
```

```bash
# Tester depuis un Pod
kubectl run curl-test --rm -it --image=curlimages/curl --restart=Never \
  -- curl -s http://api-svc.production.svc.cluster.local/healthz
```

### Headless (clusterIP: None)

Pas d'IP virtuelle : le DNS renvoie directement les IP de tous les Pods prêts. Indispensable pour les StatefulSets et les clients qui font leur propre équilibrage (gRPC, base de données, quorum).

```yaml
spec:
  clusterIP: None
  selector:
    app: postgres
  ports:
    - port: 5432
```

```bash
# nslookup renvoie une ligne par Pod, avec leur IP réelle
kubectl run dns-check --rm -it --image=busybox:1.36 --restart=Never \
  -- nslookup postgres.production
```

### NodePort

Ouvre un port statique (30000 à 32767 par défaut) sur chaque node. Le trafic sur `<ip-du-node>:<nodePort>` est redirigé vers les Pods. Utile pour du test ou un environnement derrière un répartiteur existant.

```yaml
spec:
  type: NodePort
  selector:
    app: api
  ports:
    - port: 80
      targetPort: 8080
      nodePort: 30080
```

### LoadBalancer

Provisionne un équilibreur externe (cloud, MetalLB) qui pointe vers les nodes en NodePort. Champ `EXTERNAL-IP` rempli une fois l'équilibreur créé ; `<pending>` signifie qu'aucun contrôleur LoadBalancer n'est là pour le provisionner.

```yaml
spec:
  type: LoadBalancer
  selector:
    app: api
  ports:
    - port: 80
      targetPort: 8080
```

```yaml
  externalTrafficPolicy: Local   # préserve l'IP source, trafic limité aux nodes qui ont un Pod
```

`externalTrafficPolicy: Local` évite un saut réseau supplémentaire et préserve l'IP client, au prix d'une répartition moins uniforme. `Cluster` (défaut) répartit partout mais SNAT l'IP source.

### ExternalName

Alias DNS vers un nom externe, sans proxy ni Endpoints : le DNS interne renvoie un CNAME.

```yaml
apiVersion: v1
kind: Service
metadata:
  name: db-externe
spec:
  type: ExternalName
  externalName: db.fournisseur.com
# Les Pods accèdent à db-externe.production.svc.cluster.local
```

## La mécanique : Endpoints et EndpointSlices

Un Service sans `selector` ne crée pas d'Endpoints automatiquement : il faut les fournir soi-même, pratique pour exposer une IP externe sous forme de Service interne.

```yaml
apiVersion: v1
kind: Endpoints
metadata:
  name: api-svc
subsets:
  - addresses:
      - ip: 10.20.1.5
    ports:
      - port: 8080
```

Depuis Kubernetes 1.21, les EndpointSlices remplacent les Endpoints (meilleur passage à l'échelle) :

```bash
kubectl get endpointslice -n production
kubectl get endpoints api-svc            # toujours lisible, en amont des slices
kubectl describe svc api-svc             # Endpoints vides = aucun Pod prêt derrière
```

Service avec Endpoints vides : le DNS résout, la connexion est refusée. Diagnostic réflexe : `kubectl get endpoints` avant de soupçonner le réseau.

## Session affinity

Par défaut, la répartition se fait quasi aléatoirement (iptables/IPVS ou eBPF). Pour coller un client à un Pod (application avec état en mémoire) :

```yaml
spec:
  sessionAffinity: ClientIP
  sessionAffinityConfig:
    clientIP:
      timeoutSeconds: 10800
```

Remarque : si l'application garde un état, préférer StatefulSet ou un cache externe ; l'affinité par IP casse dès que plusieurs clients passent derrière le même NAT.

## Commandes utiles

```bash
kubectl get svc -A
kubectl get svc api-svc -o wide
kubectl describe svc api-svc                      # Endpoints, NodePort, événements
kubectl get endpointslice -l kubernetes.io/service-name=api-svc

# Le DNS complet du Service
kubectl run dns-check --rm -it --image=busybox:1.36 --restart=Never \
  -- nslookup api-svc.production.svc.cluster.local

# Exposer un déploiement existant
kubectl expose deployment api --port=80 --target-port=8080 --name=api-svc

# Proxy temporaire vers un Service (accéder au dashboard)
kubectl port-forward svc/api-svc 8080:80

# Créer un Service vers une IP externe
kubectl apply -f endpoints.yaml
```

## Attention aux chemins d'accès externes

| Méthode | Usage |
|---|---|
| Ingress / Gateway API | Exposition HTTP/HTTPS, la méthode de référence |
| LoadBalancer | TCP brut, chaque Service consomme un équilibreur |
| NodePort | Test, debug, derrière un répartiteur existant |
| kubectl port-forward | Accès local ponctuel, jamais en production |

NodePort en production reste possible mais consomme un port fixe par Service et expose tout le cluster : préférer l'Ingress ou la Gateway API pour du HTTP.

## Pièges courants

- Les labels du selector doivent matcher exactement les labels du Pod template. Un label manquant sur les Pods : le Service pointe vers un ensemble vide, DNS répond, connexions refusées.
- `targetPort` par nom (`http`) exige que le Pod déclare `containerPort: 8080` avec `name: http` : renommer le port casse la résolution.
- Un Service sans `selector` n'a pas d'Endpoints automatiques : soit des Endpoints manuels, soit un Service vide qui ne route rien.
- `externalTrafficPolicy: Local` fait apparaître des timeouts intermittents : si le node qui reçoit le trafic n'a aucun Pod prêt, le paquet est perdu. Bien penser la répartition des Pods.
- LoadBalancer `<pending>` : vérifier qu'un contrôleur existe (cloud-controller-manager, MetalLB en bare-metal).
- Un Service en `ExternalName` n'est pas joignable en TCP direct depuis tous les clients : certains résolveurs gèrent mal le CNAME, surtout pour des bases de données.
- Changer le type d'un Service (`ClusterIP` vers `LoadBalancer`) est possible sans recréation, mais changer `clusterIP` ou le `selector` d'un Service existant ne l'est pas toujours proprement : supprimer et recréer dans le doute.
- Un Service expose tout son port à tout le cluster : si l'isolation réseau est un enjeu, ajouter des NetworkPolicies sur l'ingress du Service.

## Références

- https://kubernetes.io/docs/concepts/services-networking/service/
- https://kubernetes.io/docs/tasks/access-application-cluster/service-access-application-cluster/
- https://kubernetes.io/docs/reference/networking/virtual-ips/
