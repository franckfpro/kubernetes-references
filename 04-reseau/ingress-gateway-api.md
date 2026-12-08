# Ingress et Gateway API

## Contexte

Ces deux API exposent les Services à l'extérieur du cluster au niveau HTTP/HTTPS. L'Ingress est l'API historique, orientée annotations et dépendante du contrôleur installé. La Gateway API en est le successeur : rôles séparés (GatewayClass, Gateway, routes), plus expressive (headers, pondération, redirections natives), plus portable. Tout nouveau projet a intérêt à partir sur la Gateway API.

## Ingress

### Le rôle du contrôleur

Une ressource Ingress seule ne fait rien : c'est un manifest déclaratif qu'un contrôleur implémente (ingress-nginx, Traefik, Envoy, HAProxy). Le contrôleur regarde tous les Ingress du cluster et configure son proxy. Sans contrôleur installé, les Ingress restent à l'état de déclarations.

```bash
# Vérifier qu'un contrôleur tourne
kubectl get pods -n ingress-nginx
kubectl get ingressclasses          # nginx, traefik, ...
```

### Manifest de référence

```yaml
apiVersion: networking.k8s.io/v1
kind: Ingress
metadata:
  name: monapp
  namespace: production
  annotations:
    cert-manager.io/cluster-issuer: letsencrypt-prod
    nginx.ingress.kubernetes.io/proxy-body-size: "20m"
spec:
  ingressClassName: nginx            # obligatoire, ou via --ingress-class
  tls:
    - hosts:
        - monapp.example.com
      secretName: monapp-tls         # cert-manager ou manuel
  rules:
    - host: monapp.example.com
      http:
        paths:
          - path: /api
            pathType: Prefix
            backend:
              service:
                name: api-svc
                port:
                  number: 80
          - path: /
            pathType: Prefix
            backend:
              service:
                name: web-svc
                port:
                  number: 80
```

Champs clés :

- `pathType: Prefix` (préfixe de chemin, recommandé), `Exact` (correspondance exacte), `ImplementationSpecific` (au contrôleur de décider).
- Le premier path le plus long gagne chez la plupart des contrôleurs ; les Ingress qui se recouvrent entre namespaces produisent des comportements indéfinis.
- `spec.tls.secretName` : le certificat TLS. Avec cert-manager, ce Secret est rempli et renouvelé automatiquement.

### Annotations courantes (ingress-nginx)

```yaml
metadata:
  annotations:
    nginx.ingress.kubernetes.io/rewrite-target: /$2
    nginx.ingress.kubernetes.io/use-regex: "true"
    nginx.ingress.kubernetes.io/proxy-body-size: "20m"
    nginx.ingress.kubernetes.io/proxy-read-timeout: "120"
    nginx.ingress.kubernetes.io/whitelist-source-range: "10.0.0.0/8"
    nginx.ingress.kubernetes.io/limit-rps: "50"
```

Les annotations varient d'un contrôleur à l'autre : c'est le principal facteur de non-portabilité des Ingress.

### Commandes utiles

```bash
kubectl get ingress -A
kubectl describe ingress monapp
kubectl get ingress monapp -o jsonpath='{.status.loadBalancer.ingress[*].ip}'

# Voir la configuration générée par ingress-nginx
kubectl exec -n ingress-nginx deploy/ingress-nginx-controller -- cat /etc/nginx/nginx.conf | less

# Tester
curl -H "Host: monapp.example.com" http://<EXTERNAL-IP>/
curl -kv --resolve monapp.example.com:443:<EXTERNAL-IP> https://monapp.example.com/
```

## Gateway API

### Modèle en trois rôles

- GatewayClass : le type d'infrastructure (équivalent ingressClass), géré par le fournisseur du contrôleur.
- Gateway : l'instance concrète, avec ses écouteurs (listeners) et son TLS.
- HTTPRoute / GRPCRoute / TLSRoute : le routage du trafic vers les Services, rattaché à une ou plusieurs Gateway.

Séparation utile : l'équipe plateforme possède les Gateway, les équipes applicatives possèdent leurs routes, sans annotations propriétaires.

### Manifests de référence

```yaml
apiVersion: gateway.networking.k8s.io/v1
kind: Gateway
metadata:
  name: prod-gateway
  namespace: production
spec:
  gatewayClassName: nginx            # dépend du contrôleur installé
  listeners:
    - name: http
      port: 80
      protocol: HTTP
    - name: https
      port: 443
      protocol: HTTPS
      tls:
        mode: Terminate
        certificateRefs:
          - name: monapp-tls
---
apiVersion: gateway.networking.k8s.io/v1
kind: HTTPRoute
metadata:
  name: monapp
  namespace: production
spec:
  parentRefs:
    - name: prod-gateway
  hostnames:
    - monapp.example.com
  rules:
    - matches:
        - path:
            type: PathPrefix
            value: /api
      backendRefs:
        - name: api-svc
          port: 80
        - name: api-svc-v2
          port: 80
          weight: 10                 # canary natif, sans annotation
    - matches:
        - path:
            type: PathPrefix
            value: /
      filters:
        - type: RequestRedirect
          requestRedirect:
            scheme: https
            statusCode: 301
      backendRefs:
        - name: web-svc
          port: 80
```

### Installation du support

La Gateway API nécessite des CRDs installés séparément, puis un contrôleur compatible :

```bash
# CRDs standards
kubectl apply -f https://github.com/kubernetes-sigs/gateway-api/releases/download/v1.2.1/standard-install.yaml

# Contrôleur : ingress-nginx (via gateway-api), Envoy Gateway, Traefik, Cilium
# Vérifier que la Gateway est acceptée
kubectl get gateway prod-gateway
kubectl describe gateway prod-gateway      # conditions Accepted, Programmed
kubectl get gateway prod-gateway -o jsonpath='{.status.addresses}'
```

### Commandes utiles

```bash
kubectl get gatewayclasses,gateways,httproutes -A
kubectl describe httproute monapp
kubectl get httproute monapp -o jsonpath='{.status.parents}'    # conditions de chaque parent
```

## Ingress vs Gateway API

| Critère | Ingress | Gateway API |
|---|---|---|
| Modèle | Une ressource, annotations propriétaires | Classes, Gateway, routes séparés |
| Séparation des rôles | Non | Oui (plateforme vs équipes) |
| Poids de trafic (canary) | Annotations du contrôleur | `weight` natif |
| Redirections, headers | Annotations | Filtres natifs |
| maturité | Stable, très répandu | Conforme (v1) depuis Kubernetes 1.29 environ, adoption croissante |
| TLS par listener | Section tls | Listeners TLS riches, cross-namespace contrôlé |

## Pièges courants

- Ingress sans contrôleur : le champ ADDRESS reste vide et le Service du contrôleur n'a pas d'IP. Vérifier d'abord `kubectl get ingressclass` et les Pods du contrôleur.
- Le Service cible doit exister et avoir des Endpoints prêts : un Ingress pointant vers un Service sans Pods prêts retourne 503. Vérifier `kubectl get endpoints <svc>`.
- TLS : le certificat doit couvrir exactement le `host` ; un SAN manquant donne une erreur navigateur silencieuse côté curl avec `-k`. Vérifier avec `openssl s_client -connect <ip>:443 -servername monapp.example.com`.
- Recouvrement de paths entre Ingress de namespaces différents : comportement indéfini selon les contrôleurs. Isoler par host ou sous-domaine.
- `pathType` absent : rejeté en `networking.k8s.io/v1`.
- Chez ingress-nginx, les rewrite-target regex complexes sont une source classique de redirections en boucle : tester avec `curl -v` et inspecter la config générée dans le Pod du contrôleur.
- Gateway API : le CRD installé (experimental vs standard) limite les champs disponibles ; un champ présent dans la doc mais rejeté signifie souvent un CRD standard trop ancien.
- MTU et gros en-têtes : des requêtes avec beaucoup de cookies peuvent échouer alors que les petites passent ; régler `proxy-buffer-size` côté contrôleur.
- La ressource Ingress est dans un namespace, mais le contrôleur est global : un Ingress mal écrit dans un namespace peut impacter le trafic d'un autre si les hosts se recouvrent.

## Références

- https://kubernetes.io/docs/concepts/services-networking/ingress/
- https://kubernetes.io/docs/concepts/services-networking/gateway/
- https://gateway-api.sigs.k8s.io/
- https://kubernetes.github.io/ingress-nginx/user-guide/nginx-configuration/annotations/
