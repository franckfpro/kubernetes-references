# Security contexts

## Contexte

Un security context règle les privilèges et les contrôles d'accès d'un Pod et de ses conteneurs : identité Unix, capacités Linux, filesystem en lecture seule, profil seccomp, SELinux. Objectif principal : le principe du moindre privilège, pour qu'une compromission de conteneur ait l'impact le plus réduit possible.

## Manifest de référence (niveau restricted)

```yaml
apiVersion: v1
kind: Pod
metadata:
  name: mon-app
spec:
  securityContext:                  # niveau Pod : s'applique à tous les conteneurs
    runAsNonRoot: true
    runAsUser: 10001
    runAsGroup: 10001
    fsGroup: 20001                  # groupe propriétaire des volumes montés
    fsGroupChangePolicy: OnRootMismatch   # accélère le démarrage sur gros volumes
    seccompProfile:
      type: RuntimeDefault
  containers:
    - name: web
      image: registry.example.com/mon-app:1.5.0
      securityContext:              # niveau conteneur : précise ou durcit le Pod
        allowPrivilegeEscalation: false
        readOnlyRootFilesystem: true
        runAsNonRoot: true
        capabilities:
          drop: ["ALL"]
          add: ["NET_BIND_SERVICE"] # seulement si l'app écoute sous 1024
        # seccompProfile:           # peut être précisé par conteneur
        #   type: Localhost
        #   localhostProfile: profiles/mon-app.json
      volumeMounts:
        - name: tmp
          mountPath: /tmp
        - name: cache
          mountPath: /var/cache
  volumes:
    - name: tmp
      emptyDir: {}
    - name: cache
      emptyDir: {}
```

## Champs essentiels

### Identité

| Champ | Rôle |
|---|---|
| `runAsUser` / `runAsGroup` | UID/GID d'exécution des processus |
| `runAsNonRoot: true` | Refuse de démarrer si l'image tourne en root (UID 0) |
| `fsGroup` | Groupe appliqué aux volumes : évite les problèmes de permissions sur les PVC |
| `supplementalGroups` | Groupes additionnels |

Piège fréquent : `runAsNonRoot: true` avec une image dont le USER est root. Le Pod ne démarre pas, avec une erreur `container has runAsNonRoot and image will run as root`. Correctif : `USER 10001` dans le Dockerfile ou `runAsUser` explicite.

### Filesystem

- `readOnlyRootFilesystem: true` : la racine du conteneur devient immuable. Toute écriture applicative doit viser un volume monté (`/tmp`, `/var/cache` en emptyDir). Réduit fortement la surface d'attaque, mais casse les applications qui écrivent partout : à tester.
- `allowPrivilegeEscalation: false` : empêche l'obtention de privilèges via les bits setuid du filesystem. À mettre partout, sauf besoin explicite.

### Capacités Linux

Les capacités fragmentent les privilèges root. Le pattern recommandé : tout retirer, puis n'ajouter que le nécessaire.

```yaml
capabilities:
  drop: ["ALL"]
  add: ["NET_BIND_SERVICE"]   # binder un port < 1024
```

Capacités courantes : `NET_BIND_SERVICE` (ports privilégiés), `CHOWN`, `DAC_OVERRIDE`, `NET_ADMIN` (à éviter), `SYS_TIME`.

### Isolation renforcée

```yaml
# privilegié : à proscrire sauf besoin système explicite (CNI, opérateurs de stockage)
securityContext:
  privileged: true

# SELinux (clusters qui le supportent)
securityContext:
  seLinuxOptions:
    level: "s0\:c123,c456"

# Host namespaces : à proscrire, expose le node
spec:
  hostPID: false
  hostIPC: false
  hostNetwork: false
```

## Pod Security Standards

Trois profils définis par Kubernetes, appliqués par admission (Pod Security Admission, intégré depuis Kubernetes 1.25) :

| Profil | Effet | Usage |
|---|---|---|
| privileged | Aucune restriction | Composants système (CNI, storage) |
| baseline | Bloque les escalades évidentes (hostNetwork, hostPID, privileged) | Applications courantes |
| restricted | Moindre privilège strict : runAsNonRoot, seccomp, drop ALL | Applications conformes à la politique |

Application par labels de namespace :

```bash
# Durcir progressivement : audit puis warn puis enforce
kubectl label ns production \
  pod-security.kubernetes.io/enforce=restricted \
  pod-security.kubernetes.io/enforce-version=latest \
  pod-security.kubernetes.io/warn=restricted \
  pod-security.kubernetes.io/audit=restricted
```

Le mode `audit` journalise les violations sans bloquer : commencer par lui pour mesurer l'impact avant d'appliquer `enforce`.

## Commandes utiles

```bash
# Vérifier le security context effectif d'un Pod
kubectl get pod mon-app -o jsonpath='{.spec.securityContext}'
kubectl get pod mon-app -o jsonpath='{.spec.containers[*].securityContext}'

# Voir l'UID réel des processus du conteneur
kubectl exec mon-app -- ps -o user,pid,comm
kubectl exec mon-app -- id

# Tester l'écriture sur la racine
kubectl exec mon-app -- touch /tmp/test       # doit réussir (emptyDir)
kubectl exec mon-app -- touch /etc/test       # doit échouer (readOnlyRootFilesystem)

# Vérifier les labels de Pod Security d'un namespace
kubectl get ns production --show-labels | grep pod-security

# Auditer les Pods privilégiés du cluster
kubectl get pods -A -o json | jq '.items[] | select(.spec.containers[]?.securityContext.privileged == true) | {ns: .metadata.namespace, pod: .metadata.name}'

# Auditer les Pods qui tournent en root
kubectl get pods -A -o json | jq '.items[] | select(.spec.containers[]?.securityContext.runAsNonRoot != true) | {ns: .metadata.namespace, pod: .metadata.name}'
```

## Pièges courants

- `runAsNonRoot: true` sans `runAsUser` explicite : le contrôle se fait sur l'UID déclaré dans l'image. Si l'image ne définit pas de USER, le Pod ne démarre pas. Corriger l'image en priorité.
- `fsGroup` manquant sur un volume block/NFS : les fichiers créés par un conteneur avec UID 10001 sont inaccessibles au suivant. `fsGroup` résout la propriété des volumes, pas celle des fichiers applicatifs préexistants.
- `readOnlyRootFilesystem: true` et l'application écrit dans `/tmp` ou `/run` : crash au démarrage. Monter des emptyDir sur les chemins d'écriture, listés par le message d'erreur.
- `privileged: true` trouvé dans un manifest copié d'un tutoriel : presque toujours inutile pour une application. Le retirer, tester, et réajouter seulement si un besoin système précis apparaît.
- Les images de base Ubuntu/Debian ont souvent des binaires setuid (`ping`, `su`) : avec `allowPrivilegeEscalation: false` et `drop: ALL`, certains outils cessent de fonctionner. Utiliser des images distroless ou alpine réduites.
- `hostNetwork: true` exposé involontairement : le Pod partage la pile réseau du node, y compris l'accès aux services locaux du node (kubelet, etcd local). À réserver aux DaemonSets système.
- Les Pod Security Standards ne s'appliquent qu'au moment de la création : un Pod privilégié déjà en place continue de tourner après un durcissement du namespace. Vérifier les Pods existants après chaque changement.
- La modification des securityContexts d'un Pod en cours : impossible sur les champs immuables. Supprimer et recréer le Pod (via le Deployment pour les Pods gérés).
- Le seccomp `RuntimeDefault` est un bon défaut, mais certains runtimes ou noyaux anciens le rejettent : vérifier la compatibilité avant de le généraliser.

## Références

- https://kubernetes.io/docs/tasks/configure-pod-container/security-context/
- https://kubernetes.io/docs/concepts/security/pod-security-standards/
- https://kubernetes.io/docs/concepts/security/pod-security-admission/
