# Runbook : ImagePullBackOff / ErrImagePull

## Symptômes

- Pods bloqués en `ImagePullBackOff` ou `ErrImagePull`, jamais en Running.
- Le `RESTARTS` n'augmente pas : le conteneur ne démarre jamais, c'est le tirage de l'image qui échoue.
- Sur un Deployment, tous les nouveaux réplicas sont touchés ; les anciens, si la version précédente tournait, continuent de tourner.

```bash
kubectl get pods -A | grep -E 'ImagePull|ErrImage'
kubectl get pod mon-pod -n production \
  -o custom-columns='NAME:.metadata.name,IMAGE:.spec.containers[*].image,STATE:.status.containerStatuses[*].state.waiting.reason'
```

## Diagnostic en 5 commandes

```bash
# 1. Le message d'erreur exact est dans les événements
kubectl describe pod mon-pod -n production | sed -n '/Events:/,$p'

# 2. Quelle image, quel registre ?
kubectl get pod mon-pod -n production \
  -o jsonpath='{.spec.containers[*].image}{"\n"}{.spec.initContainers[*].image}{"\n"}'

# 3. Un imagePullSecret est-il présent sur le Pod ou le ServiceAccount ?
kubectl get pod mon-pod -n production \
  -o jsonpath='{.spec.imagePullSecrets}{"\n"}{.spec.serviceAccountName}{"\n"}'
kubectl get sa <sa> -n production -o jsonpath='{.imagePullSecrets}'

# 4. Le Secret existe-t-il et a-t-il le bon type ?
kubectl get secret regcred -n production -o jsonpath='{.type}'
# attendu : kubernetes.io/dockerconfigjson

# 5. L'image existe-t-elle réellement au registre ?
# (depuis un poste avec les credentials équivalents)
docker pull <image>
```

## Décoder le message d'erreur

Le texte de l'event classe la cause :

| Message | Cause | Correction |
|---|---|---|
| `manifest unknown` / `not found` | Tag inexistant, image jamais poussée | Vérifier le tag et le registre |
| `unauthorized: authentication required` | Credentials manquants ou expirés | imagePullSecrets |
| `denied: requested access to the resource is denied` | Repo privé, droits insuffisants | Credentials avec pull sur ce repo |
| `toomanyrequests` | Rate limit du registre (Docker Hub) | Payer/mirrorer, backoff |
| `connection refused` / `i/o timeout` | Registre injoignable, DNS, proxy | Réseau, egress, DNS |
| `no such host` | Nom de registre erroné ou DNS | Corriger le nom, vérifier le DNS |
| `image pull policy conflicts` / `InvalidImageName` | Nom mal formé | Corriger le manifest |

## Causes et corrections

### Tag inexistant ou image jamais poussée

Cas le plus fréquent en CI/CD : le manifest pointe vers un tag qui n'existe pas (typo, tag pas encore poussé, digest écrasé).

```bash
kubectl get pod mon-pod -o jsonpath='{.spec.containers[0].image}'
# Vérifier le tag exact au registre :
curl -s https://registry.example.com/v2/mon-app/tags/list | jq .
```

Corrections : repousser l'image, corriger le tag dans le manifest, ou repasser à la dernière version saine (`kubectl rollout undo deployment/mon-app`). Prévention : `imagePullPolicy: IfNotPresent` avec des tags immuables (digest ou version sémantique, jamais `latest`).

### Credentials manquants, expirés ou au mauvais endroit

Un registre privé exige un Secret de type `kubernetes.io/dockerconfigjson`, référencé soit sur le Pod, soit sur le ServiceAccount (alors hérité par tous les Pods qui l'utilisent).

```bash
# Créer le Secret
kubectl create secret docker-registry regcred \
  --docker-server=registry.example.com \
  --docker-username=user \
  --docker-password=<token> \
  -n production

# Le référencer sur le Pod
# spec.imagePullSecrets: [{name: regcred}]
# ou sur le ServiceAccount pour tout le namespace :
kubectl patch sa default -n production -p '{"imagePullSecrets":[{"name":"regcred"}]}'
```

Pièges : le Secret est namespacé (à recréer dans chaque namespace), le token a expiré (token d'API cloud, mot de passe GitLab), le `--docker-server` ne correspond pas exactement au registre du manifest (port inclus ou non, chemin du projet).

### Rate limiting du registre

Signature : erreurs `toomanyrequests` intermittentes, touchant tous les Pods qui tirent de Docker Hub, surtout après un incident de scale ou lors des mises à jour en masse.

Corrections : authentification Docker Hub (quotit supérieur), mirror interne (registry en cache pull-through), images de base remirorées dans le registre d'entreprise. Prévention : `imagePullPolicy: IfNotPresent` et tags immuables évitent de retélécharger inutilement.

### Réseau et DNS

```bash
# Depuis un Pod de test : le registre est-il joignable ?
kubectl run netcheck --rm -it --image=nicolaka/netshoot --restart=Never -- \
  curl -v https://registry.example.com/v2/
# et le DNS
kubectl run netcheck2 --rm -it --image=busybox:1.36 --restart=Never -- nslookup registry.example.com
```

Causes : NetworkPolicy egress trop stricte (voir la fiche network-policies.md, penser à autoriser l'egress vers le registre), proxy d'entreprise non configuré sur les nodes (variables d'environnement du containerd/kubelet), DNS de cluster en panne (voir cni-dns.md), egress cloud bloqué.

### Cas particulier : runtime containerd et registres avec TLS auto-signé

Sur un cluster on-premise avec un registre interne auto-signé, c'est la configuration de containerd (pas Kubernetes) qui doit faire confiance à la CA :

```toml
# /etc/containerd/config.toml
[plugins."io.containerd.grpc.v1.cri".registry.configs."registry.example.com".tls]
  ca_file = "/etc/containerd/certs/registry-ca.crt"
```

Modifier la config, redémarrer containerd, puis supprimer le Pod (le pull retente).

## Approfondissement

```bash
# Tester le pull manuellement depuis le node (via SSH ou kubectl debug node)
kubectl debug node/<node> -it --image=registry.k8s.io/crictl
crictl pull <image>

# Comparer avec un Pod sain qui tourne avec la même image
kubectl get pods -A -o wide | grep <image>
```

Si le pull réussit depuis un node mais pas depuis un autre : configuration de containerd incohérente entre nodes, ou CA absente sur certains. Si tous échouent : registre, credentials, réseau de sortie du cluster.

## Mesures d'urgence

- Repasser à la dernière version d'image connue saine : `kubectl rollout undo deployment/mon-app -n production`.
- Forcer le retentage du pull : supprimer le Pod (le pull est retenté) ; `kubectl rollout restart` pour tous les réplicas d'un coup.
- Si le registre est en panne : pointer vers un mirror ou une image en cache dans un registre secondaire ; rééchelonner les déploiements après rétablissement.
- Ne pas mettre `imagePullPolicy: Never` pour contourner : le Pod démarrera avec une image éventuellement absente du node, sans garantie d'être la bonne version.

## Prévention

- Tags immuables (versions sémantiques ou digests), jamais `latest` : un `latest` recréé au registre fait diverger les nodes entre eux sans erreur visible.
- `imagePullPolicy: IfNotPresent` explicite (le défaut, mais à écrire pour la relecture) : évite de retélécharger des images déjà présentes.
- Les imagePullSecrets posés sur des ServiceAccounts dédiés par namespace, pas patchés sur `default`.
- Les CI/CD qui vérifient le pull avant la promotion (pull + scan de l'image depuis le registre cible).
- Un mirror pull-through pour Docker Hub, et des images de base dans le registre d'entreprise : supprime la dépendance au rate limit.
- Surveiller `kubectl get pods -A --field-selector status.phase=Pending` : les ImagePullBackOff y apparaissent avant d'impacter les utilisateurs.
- La matrice des registres et de leurs credentials documentée par environnement : la moitié des incidents de ce type est une question de credentials.

## Liens

- Fiche pods.md (imagePullPolicy, imagePullSecrets)
- Fiche network-policies.md (egress vers le registre)
- Fiche cni-dns.md (DNS de cluster)
- Runbook crashloopbackoff.md (si le conteneur démarre puis meurt)
- https://kubernetes.io/docs/concepts/containers/images/
