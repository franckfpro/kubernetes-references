# CNI et DNS de cluster

## Contexte

Deux briques invisibles tant qu'elles fonctionnent : le plugin CNI (Container Network Interface) implémente le modèle réseau (IP par Pod, routage inter-nodes), et CoreDNS résout les noms internes du cluster. La plupart des problèmes de connectivité aléatoires entre Pods remontent à l'une des deux.

## Le rôle du CNI

Le kubelet confie au plugin CNI la création de l'interface réseau de chaque Pod et le routage de ses paquets. Le CNI répond à quatre exigences du modèle réseau : une IP unique par Pod, la communication directe entre Pods sans NAT, la communication entre nodes et Pods sans NAT, et l'IP vue par un Pod égale à l'IP vue par les autres.

### Comparatif des CNI courants

| CNI | Encapsulation | NetworkPolicy | Points forts | Points de vigilance |
|---|---|---|---|---|
| Flannel | VXLAN | Non | Simplicité, idéal labo | Pas de politiques réseau |
| Calico | BGP ou VXLAN/IP-in-IP | Oui (propres) | Maturité, performance, eBPF en option | BGP exige un réseau routable |
| Cilium | VXLAN ou routage direct | Oui + NetworkPolicy L7 | eBPF natif, observabilité L7, chiffrement | Noyau récent exigé, complexité |
| Weave | Mesh VXLAN | Oui | Chiffrement intégré | Projet moins actif |

Le choix conditionne : le support des NetworkPolicies, le chiffrement du trafic inter-nodes, l'observabilité réseau (Hubble avec Cilium) et la performance.

### Commandes de diagnostic CNI

```bash
# Vérifier que les Pods du CNI tournent sur chaque node
kubectl get pods -n kube-system | grep -E 'cilium|calico|flannel|weave'

# Voir la configuration CNI d'un node
kubectl get node <node> -o jsonpath='{.metadata.annotations.projectcalico\.org/IPv4Address}'
docker exec -it kind-control-plane ls /etc/cni/net.d/   # selon l'environnement

# Tester la connectivité inter-Pods depuis un Pod jetable
kubectl run netcheck --rm -it --image=nicolaka/netshoot --restart=Never -- bash
# dans le Pod : ping <ip-pod-cible>, nc -zv <ip> <port>, traceroute <ip>

# Vérifier qu'un Pod a bien reçu une IP
kubectl get pod mon-pod -o jsonpath='{.status.podIP}'
```

Symptômes typiques d'un CNI en cause : Pods bloqués en `ContainerCreating` (le plugin CNI échoue), connectivité OK dans un node mais pas entre nodes, NetworkPolicies ignorées (CNI non compatible, ex. Flannel).

## DNS de cluster

### Ce que CoreDNS fournit

Le Service `kube-dns` (namespace `kube-system`) expose CoreDNS. Chaque Pod hérite d'un fichier `/etc/resolv.conf` pointant vers lui :

```text
nameserver 10.96.0.10
search production.svc.cluster.local svc.cluster.local cluster.local
options ndots:5
```

Schéma de résolution interne :

```text
mon-service          → cherché dans les search domains : mon-service.production.svc.cluster.local
mon-service.prod     → FQDN de Service : <service>.<namespace>.svc.cluster.local
10.2.3.4             → résolution PTR inverse des Services
api.monapp.com       → transmis au résolveur amont du node (DNS externe)
```

### dnsPolicy et dnsConfig

```yaml
spec:
  dnsPolicy: ClusterFirst     # défaut : interne d'abord, externe ensuite
  # ClusterFirstWithHostNet : obligatoire pour les Pods en hostNetwork
  # Default : le Pod utilise le DNS du node (pas de noms internes)
  # None : config entièrement fournie par dnsConfig
  dnsConfig:
    options:
      - name: ndots
        value: "2"
      - name: single-request-reopen
    searches:
      - production.svc.cluster.local
```

### Commandes de diagnostic DNS

```bash
# Pod de test avec outils DNS
kubectl run dnsutils --rm -it --image=busybox:1.36 --restart=Never -- sh

# dans le Pod
nslookup web.production.svc.cluster.local
nslookup web.production                       # forme courte
cat /etc/resolv.conf
wget -qO- --timeout=2 http://web.production:80

# Depuis l'hôte (kubectl exec équivalent)
kubectl exec dnsutils -- nslookup kube-dns.kube-system.svc.cluster.local

# Inspecter CoreDNS
kubectl get pods -n kube-system -l k8s-app=kube-dns -o wide
kubectl logs -n kube-system -l k8s-app=kube-dns -f
kubectl get cm coredns -n kube-system -o yaml    # Corefile
kubectl get endpoints kube-dns -n kube-system
```

Activer temporairement le log de CoreDNS (à retirer ensuite) :

```bash
kubectl edit cm coredns -n kube-system
# dans le Corefile, ajouter "log" dans le bloc ".:53"
kubectl delete pod -n kube-system -l k8s-app=kube-dns   # recharger la config
```

### Le piège ndots

Avec `ndots:5` (défaut), tout nom ayant moins de 5 points est d'abord tenté dans chaque search domain avant d'être transmis au résolveur externe. Une requête vers `api.monapp.com` (2 points) génère donc jusqu'à 4 requêtes internes avant la vraie. Conséquences : latence DNS accrue et charge sur CoreDNS pour le trafic externe.

Correctifs possibles :

- Utiliser le FQDN avec point final : `api.monapp.com.` résout en une seule requête.
- Réduire `ndots` à 2 via `dnsConfig` pour les Pods qui font beaucoup d'appels externes.
- Déployer NodeLocal DNSCache pour mettre en cache le DNS sur chaque node.

## Résilience du DNS

- CoreDNS tourne généralement en 2 réplicas ; sous forte charge (cluster volumineux, `ndots` élevé), l'augmenter et activer l'autoscaling (cluster-proportional-autoscaler).
- NodeLocal DNSCache : un cache DNSDaemonSet par node réduit la latence et les pertes de conntrack. Le champ à cacher pour un Pod reste identique si le Pod utilise `dnsPolicy: ClusterFirst` avec la configuration du cache.
- Un Pod qui fait beaucoup de requêtes sortantes gagne à ajouter `single-request-reopen` : contourne une race connue de résolution A/AAAA avec conntrack.

## Pièges courants

- `ImagePullBackOff` et erreurs réseau en cascade après un incident CoreDNS : tous les tirages d'images par nom DNS échouent. Vérifier d'abord `kubectl get pods -n kube-system -l k8s-app=kube-dns`.
- Un Pod en `hostNetwork: true` sans `dnsPolicy: ClusterFirstWithHostNet` perd la résolution interne : il utilise le DNS du node.
- DNS cache négatif : après un changement de nom de Service, les Pods peuvent garder une réponse NXDOMAIN en cache quelques secondes. Attendre plutôt que tout redémarrer.
- Service sans Pod prêt derrière : le DNS répond, mais la connexion est refusée. Distinguer la résolution (DNS) du routage (Endpoints vides).
- Modifier le Corefile d'un ConfigMap ne recharge pas CoreDNS : il faut supprimer les Pods de CoreDNS pour qu'ils reprennent la config.
- Une NetworkPolicy qui filtre le DNS oublie d'autoriser UDP/TCP 53 vers kube-dns : les Pods se retrouvent sans résolution, symptôme déconcertant.
- MTU en cause sur certains CNI en VXLAN : paquets volumineux qui passent, gros payloads qui échouent (TLS handshake bloqué, images qui ne tirent pas). Vérifier la MTU du CNI vs le réseau hôte.

## Références

- https://kubernetes.io/docs/concepts/cluster-administration/networking/
- https://kubernetes.io/docs/concepts/services-networking/dns-pod-service/
- https://kubernetes.io/docs/tasks/administer-cluster/coredns/
- https://kubernetes.io/docs/tasks/administer-cluster/nodelocaldns/
