# NetworkPolicies

## Contexte

Par défaut, tous les Pods d'un cluster peuvent communiquer entre eux : c'est le modèle réseau Kubernetes. Une NetworkPolicy est un pare-feu déclaratif, évalué par le CNI, qui restreint le trafic entrant (ingress) et sortant (egress) des Pods sélectionnés. Principe à retenir : dès qu'une NetworkPolicy sélectionne un Pod, tout le trafic non explicitement autorisé vers ce Pod est refusé.

## Prérequis fondamental

Le plugin CNI doit implémenter les NetworkPolicies. Flannel les ignore : les manifests s'appliquent sans erreur mais ne filtrent rien. Vérifier avant toute chose.

```bash
kubectl get pods -n kube-system | grep -E 'cilium|calico|weave'
# Cilium, Calico, Weave : support. Flannel : non.
```

## Manifest de référence

```yaml
apiVersion: networking.k8s.io/v1
kind: NetworkPolicy
metadata:
  name: api-default-deny
  namespace: production
spec:
  podSelector:
    matchLabels:
      app: api
  policyTypes:
    - Ingress
    - Egress
  ingress:
    - from:
        - podSelector:
            matchLabels:
              app: web                # Pods du MÊME namespace ayant ce label
      ports:
        - protocol: TCP
          port: 8080
    - from:
        - namespaceSelector:
            matchLabels:
              name: monitoring        # Pods de namespaces étiquetés
      ports:
        - protocol: TCP
          port: 9090
  egress:
    - to:
        - namespaceSelector: {}
      ports:
        - protocol: UDP
          port: 53                    # DNS : indispensable dès qu'on filtre l'egress
        - protocol: TCP
          port: 53
    - to:
        - podSelector:
            matchLabels:
              app: postgres
      ports:
        - protocol: TCP
          port: 5432
```

## Sémantique des sélecteurs

C'est le point de confusion n°1 :

```yaml
# Pods du même namespace que la policy
podSelector:
  matchLabels:
    app: web

# Pods de TOUS les namespaces (sélecteur vide = tout sélectionner)
namespaceSelector: {}

# Pods de namespaces étiquetés, avec labels de Pod quelconques
namespaceSelector:
  matchLabels:
    name: monitoring

# Pods avec un label donné, dans des namespaces étiquetés (ET logique)
podSelector:
  matchLabels:
    app: exporter
  namespaceSelector:
    matchLabels:
      name: monitoring

# IP CIDR (trafic hors cluster, nodes, VPN)
ipBlock:
  cidr: 10.0.0.0/8
  except:
    - 10.1.2.0/24
```

Le piège classique : `podSelector` seul ne sélectionne que les Pods du namespace de la policy. Pour viser des Pods d'un autre namespace, il faut combiner `namespaceSelector` et `podSelector` au sein du même élément `from` (ET), pas dans deux éléments distincts (OU).

## Politiques types

### Deny all (base de tout chantier de durcissement)

```yaml
apiVersion: networking.k8s.io/v1
kind: NetworkPolicy
metadata:
  name: default-deny-all
  namespace: production
spec:
  podSelector: {}          # tous les Pods du namespace
  policyTypes:
    - Ingress
    - Egress
# Aucune règle ingress/egress : tout est refusé pour les Pods du namespace
```

Le déploiement de ce manifest est le moment où tout le monde découvre les dépendances cachées de ses applications : DNS, exports de métriques, calls vers des API externes. Procéder namespace par namespace, jamais d'un coup sur tout le cluster.

### Autoriser uniquement le trafic du même namespace

```yaml
spec:
  podSelector: {}
  policyTypes: [Ingress]
  ingress:
    - from:
        - podSelector: {}   # tout Pod du namespace courant
```

## Commandes utiles

```bash
kubectl get networkpolicy -A
kubectl describe networkpolicy api-default-deny -n production

# Voir la policy telle qu'interprétée (kubectl client-side ne montre pas le rendu CNI)
kubectl get netpol api-default-deny -n production -o yaml

# Tester en pratique depuis des Pods étiquetés
kubectl run test-allowed --rm -it --image=nicolaka/netshoot --restart=Never \
  -l app=web -n production -- curl -m 3 http://api:8080/healthz
kubectl run test-denied --rm -it --image=nicolaka/netshoot --restart=Never \
  -n production -- curl -m 3 http://api:8080/healthz   # doit échouer en timeout

# Avec Cilium : visualiser les décisions
kubectl -n kube-system exec ds/cilium -- cilium status
hubble observe --namespace production
```

Une NetPol appliquée se vérifie toujours par un test de trafic réel : `kubectl describe` ne montre pas les flux bloqués.

## Ordre et combinaison

Les NetworkPolicies s'additionnent en OR : si deux policies sélectionnent un Pod, le trafic est autorisé s'il est autorisé par l'une ou l'autre. Il n'existe pas de "deny" explicite : tout ce qui n'est pas dans une règle est refusé, et il n'y a pas de priorité entre policies.

Conséquence : on construit un modèle allow-list. Une policy permissive d'un autre namespace peut rouvrir accidentellement ce qu'une policy stricte ferme.

## Pièges courants

- DNS bloqué : dès qu'une policy egress touche un Pod, autoriser UDP/TCP 53 vers kube-dns, sinon toutes les résolutions échouent de façon intermittente.
- La policy s'applique au Pod entier, pas au conteneur : si un Pod contient un sidecar, tous les conteneurs sont soumis à la policy.
- Oublier `policyTypes` : si on ne définit que `ingress` sans le déclarer, le champ `egress` reste ouvert. Déclarer explicitement `policyTypes`.
- Health checks et traffic du node : le trafic depuis le node lui-même (kubelet probes, kube-proxy) ne peut pas être filtré et passe toujours.
- Un podSelector sur `app: web` ne matche pas les Pods dont le label a été posé après coup : les labels des Pods en cours doivent être vérifiés, `kubectl get pods --show-labels`.
- Les règles d'ingress autorisent la source mais pas le retour de session : le trafic de retour d'une connexion initiée par le Pod est géré automatiquement (stateful).
- ipBlock et le trafic via un Service NodePort : l'IP source vue par le Pod peut être l'IP du node (SNAT par kube-proxy ou par le CNI), pas celle du client. Tester réellement avant de restreindre.
- La combinaison `namespaceSelector: {}` suivi d'un second élément `from` crée un OU non voulu : relire la sémantique avant chaque règle multi-critères.

## Références

- https://kubernetes.io/docs/concepts/services-networking/network-policies/
- https://kubernetes.io/docs/tasks/administer-cluster/declare-network-policy/
- https://cilium.io/use-cases/network-policy/
