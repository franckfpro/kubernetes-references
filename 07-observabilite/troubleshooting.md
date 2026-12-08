# Troubleshooting

## Contexte

Méthode générale de diagnostic dans un cluster Kubernetes. L'objectif n'est pas d'être exhaustif sur chaque incident (les runbooks de 10-runbooks/ couvrent les cas nommés), mais de donner l'arbre de décision : quel objet regarder en premier, quelles commandes éliminent une hypothèse.

## Méthode générale

1. Situer l'objet en échec et son statut exact (`kubectl get pods -o wide`).
2. Lire les événements (`kubectl describe`, `kubectl get events`) : Kubernetes y écrit presque toujours la cause immédiate.
3. Distinguer le problème de planification (le Pod n'a pas démarré : Pending), de démarrage (le conteneur meurt : CrashLoopBackOff) et de trafic (le Pod tourne mais n'est pas joignable).
4. Monter d'un niveau à chaque étape : conteneur, Pod, contrôleur (Deployment/StatefulSet), node, cluster.

## Tableau de diagnostic par statut

| Statut | Signification | Première commande |
|---|---|---|
| `Pending` | Pas planifié, ou conteneurs pas créés | `kubectl describe pod` (events) |
| `ContainerCreating` | En cours de démarrage, souvent bloqué (volume, image) | `kubectl describe pod` (events) |
| `ImagePullBackOff` / `ErrImagePull` | Image introuvable ou pull refusé | `kubectl describe pod` + `kubectl get secret` |
| `CrashLoopBackOff` | Le conteneur démarre puis meurt en boucle | `kubectl logs --previous` |
| `OOMKilled` | Mémoire limite dépassée | `kubectl describe pod` (Last State) |
| `Running` mais non joignable | Problème réseau, probes, Service | `kubectl get endpoints` + exec/curl |
| `Terminating` (bloqué) | Finalizer, volume attaché, node mort | `kubectl get pod -o jsonpath='{.metadata.finalizers}'` |
| `Unknown` | Node injoignable | `kubectl get nodes`, `kubectl describe node` |

## Arbre de décision

### 1. Le Pod est-il créé et planifié ?

```bash
kubectl get pod mon-pod -o wide
kubectl describe pod mon-pod | sed -n '/Events:/,$p'
```

- Events `Insufficient cpu/memory` : le cluster est saturé, ou les requests sont trop élevés. Voir `kubectl describe node` (Allocated resources).
- Events `node(s) had untolerated taint` : taint/toleration incompatibles.
- Events `node(s) didn't match Pod's node affinity` : contraintes de placement trop strictes.
- Events `volume ... node affinity conflict` : PVC dans une autre zone.
- Pod reste en Pending sans event clair : vérifier les quotas (`kubectl get resourcequota -n production`), les LimitRange, et les Pods de priorité.

### 2. Le conteneur démarre-t-il ?

```bash
kubectl get pod mon-pod -o jsonpath='{.status.containerStatuses[*].state}'
kubectl logs mon-pod --previous | tail -50
```

- `CrashLoopBackOff` : cause applicative dans la plupart des cas. Les logs précédents donnent l'exception exacte.
- Cause fréquente non applicative : config ou secret manquant (`CreateContainerConfigError`), commande inexistante (`CrashLoopBackOff` immédiat, logs vides), dépendance réseau au démarrage. L'initContainer et un retry applicatif règlent le second cas.
- `OOMKilled` dans Last State : augmenter les limites mémoire, ou chercher une fuite. L'exit code 137 est la signature.

### 3. L'image se tire-t-elle ?

```bash
kubectl describe pod mon-pod | grep -A 5 'Failed to pull'
kubectl get secret regcred -o jsonpath='{.type}'
```

- `NotFound` : tag erroné, image jamais poussée, mauvais registre. Vérifier avec `docker pull <image>` depuis un poste ayant les mêmes credentials.
- `denied` / `unauthorized` : imagePullSecrets manquant sur le Pod ou le ServiceAccount.
- Intermittent : rate limiting du registre (Docker Hub), ajouter un mirror ou credentials.

### 4. Le Pod tourne-t-il mais n'est pas joignable ?

```bash
kubectl get endpoints api-svc -n production          # Endpoints vides ?
kubectl get pod -l app=api --show-labels             # labels = selector du Service ?
kubectl run netcheck --rm -it --image=nicolaka/netshoot --restart=Never -- bash
# dans le Pod : curl -v http://api-svc:80 ; nslookup api-svc ; nc -zv api-svc 80
```

- Endpoints vides : readinessProbe en échec, ou labels qui ne matchent pas le selector.
- DNS en échec : voir la fiche cni-dns.md (`nslookup kube-dns.kube-system.svc.cluster.local`).
- Connexion refusée sur le port : `targetPort` erroné, application qui écoute sur localhost au lieu de 0.0.0.0.
- Timeout : NetworkPolicy, CNI en cause, ou MTU sur des paquets volumineux.

### 5. Le node est-il en cause ?

```bash
kubectl get nodes
kubectl describe node <node>          # conditions : Ready, MemoryPressure, DiskPressure
kubectl top node <node>
```

- `MemoryPressure` / `DiskPressure` : le kubelet évince des Pods. DiskPressure est souvent dû aux images accumulées ou aux logs non tournés.
- Node `NotReady` : kubelet mort, réseau du node, ou node éteint. Les Pods basculent sur les autres nodes après le timeout du controller-manager (défaut ~5 min).
- Vérifier les Pods système : `kubectl get pods -n kube-system -o wide | grep <node>`. Un CNI mort sur le node rend tous ses Pods isolés réseau.

### 6. Le problème est-il de ressources applicatives ?

```bash
kubectl top pods --containers -n production
kubectl get hpa -n production
kubectl describe node <node> | sed -n '/Allocated resources/,/^Events/p'
```

- CPU throttlé (latence sans OOMKill) : la limite CPU est atteinte, les limites CPU serrées dégradent plus qu'elles ne protègent. Mesurer avant d'ajuster.
- Mémoire au-dessus des requests : risque d'éviction sous pression du node. Aligner requests sur la consommation réelle p95.

## Boîte à outils transverse

```bash
# Vue d'ensemble rapide d'un namespace
kubectl get all -n production
kubectl get events -n production --sort-by=.metadata.creationTimestamp

# Pod de diagnostic réseau universel
kubectl run netcheck --rm -it --image=nicolaka/netshoot --restart=Never -- bash

# Pod de diagnostic avec les permissions de voir les nodes
kubectl debug node/<node> -it --image=busybox:1.36

# Comparer ce qui tourne à ce qui est déclaré
kubectl get deploy mon-app -o yaml | less
kubectl get deploy mon-app -o jsonpath='{.spec.template.spec.containers[0].image}'
kubectl rollout status deploy/mon-app

# Vérifier la chaîne RBAC quand une action est refusée
kubectl auth can-i <verb> <resource> -n production

# Journaliser un incident : tout d'un coup
kubectl get all,events -n production -o wide > incident-$(date +%s).txt
kubectl get pod -o yaml > incident-pods-$(date +%s).yaml
```

## Règles d'or

- Ne jamais redémarrer un cluster ou un node avant d'avoir capturé les logs et les événements : l'état en panne est la seule preuve disponible.
- Un incident reproductible en local (kind, minikube) se diagnostique mieux qu'un incident en prod : reconstruire le cas minimal.
- `kubectl describe` et les events répondent à la majorité des questions : les lire avant d'imaginer une cause.
- Après correction, vérifier la convergence : `kubectl rollout status`, pas seulement le retour de `kubectl apply`.
- Documenter chaque incident résolu dans un runbook (10-runbooks/) : symptôme, cause, correction, détection. C'est ce qui transforme un diagnostic en capital.

## Références

- https://kubernetes.io/docs/tasks/debug/debug-application/debug-pods/
- https://kubernetes.io/docs/tasks/debug/debug-cluster/
- https://kubernetes.io/docs/tasks/debug/debug-application/debug-service/
