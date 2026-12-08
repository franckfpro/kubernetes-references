# RBAC

## Contexte

Le contrôle d'accès basé sur les rôles (RBAC) définit qui peut faire quoi sur quelles ressources. Quatre objets : deux rôles (Role, ClusterRole) qui déclarent des permissions, deux liaisons (RoleBinding, ClusterRoleBinding) qui les attribuent à des sujets (utilisateurs, groupes, ServiceAccounts). Le RBAC est évalué à chaque requête API, en addition : tout ce qui n'est pas accordé est refusé.

## Les quatre objets

```text
Role / ClusterRole        (permissions : verbs sur resources)
        ▲
        │ RoleBinding / ClusterRoleBinding (attribution)
        │
Utilisateur, Groupe, ServiceAccount
```

| Objet | Portée | Usage |
|---|---|---|
| Role | Un namespace | Permissions applicatives dans un namespace |
| ClusterRole | Cluster entier (ressources globales : nodes, PV) ou réutilisable | Permissions transverses, roles mutualisés |
| RoleBinding | Un namespace | Lie un Role (ou un ClusterRole) à des sujets, dans ce namespace |
| ClusterRoleBinding | Cluster entier | Attribution globale |

Astuce structurelle : un ClusterRole peut être attribué par des RoleBindings dans plusieurs namespaces. Le ClusterRole est écrit une fois, chaque namespace décide qui en bénéficie, sans le recopier.

## Manifest de référence

```yaml
# Role : permissions limitées au namespace
apiVersion: rbac.authorization.k8s.io/v1
kind: Role
metadata:
  name: deploy-reader
  namespace: production
rules:
  - apiGroups: ["apps"]
    resources: ["deployments", "replicasets"]
    verbs: ["get", "list", "watch"]
  - apiGroups: [""]
    resources: ["pods", "pods/log"]
    verbs: ["get", "list", "watch"]
---
apiVersion: rbac.authorization.k8s.io/v1
kind: RoleBinding
metadata:
  name: deploy-reader-binding
  namespace: production
subjects:
  - kind: ServiceAccount
    name: ci-bot
    namespace: ci
  - kind: User
    name: alice
    apiGroup: rbac.authorization.k8s.io
roleRef:
  kind: Role
  name: deploy-reader
  apiGroup: rbac.authorization.k8s.io
```

Champs clés :

- `apiGroups` : `""` pour le groupe core (Pods, Services, ConfigMaps), sinon le nom du groupe (`apps`, `batch`, `networking.k8s.io`).
- `resources` : les ressources au pluriel, minuscules (`deployments`, `pods/exec`, `pods/log`). Les sous-ressources s'écrivent avec un slash (`pods/exec`, `pods/portforward`).
- `verbs` : `get`, `list`, `watch`, `create`, `update`, `patch`, `delete`, `deletecollection`, ou `*`.
- `resourceNames` : restreint à des objets nommés, ex : limiter `get` à un ConfigMap précis.

## Exemples de règles courantes

```yaml
# Exécuter des commandes dans les Pods (kubectl exec)
- apiGroups: [""]
  resources: ["pods", "pods/exec"]
  verbs: ["create", "get"]       # exec = verb create sur pods/exec

# Lire les secrets d'un namespace (sensible : à réserver)
- apiGroups: [""]
  resources: ["secrets"]
  verbs: ["get", "list"]

# Autoriser un opérateur à gérer ses CRD
- apiGroups: ["mondomaine.example.com"]
  resources: ["applications", "applications/status"]
  verbs: ["get", "list", "watch", "create", "update", "patch"]

# Rejeter implicitement : pas de règle "deny" en RBAC.
# Ne pas accorder = refuser.
```

Il n'existe pas de deny explicite en RBAC : une permission accordée ailleurs s'ajoute, jamais ne se retire. Pour restreindre, il faut ne pas accorder.

## ServiceAccounts et identité des Pods

Un Pod appelle l'API avec le token de son ServiceAccount (monté automatiquement). Compte par défaut : `default`, souvent trop permissif dans les clusters legacy.

```yaml
# ServiceAccount dédié
apiVersion: v1
kind: ServiceAccount
metadata:
  name: app-api-client
  namespace: production
automountServiceAccountToken: false   # le Pod n'a pas besoin d'appeler l'API
---
# Pod qui utilise ce ServiceAccount
spec:
  serviceAccountName: app-api-client
  automountServiceAccountToken: false
```

Bonnes pratiques : jamais le ServiceAccount `default` pour une application, et `automountServiceAccountToken: false` dès que l'application n'appelle pas l'API. Le token monté est un secret utilisable depuis le Pod.

## ClusterRole et ClusterRoleBinding

```yaml
apiVersion: rbac.authorization.k8s.io/v1
kind: ClusterRole
metadata:
  name: node-reader
rules:
  - apiGroups: [""]
    resources: ["nodes"]
    verbs: ["get", "list", "watch"]
---
apiVersion: rbac.authorization.k8s.io/v1
kind: ClusterRoleBinding
metadata:
  name: node-reader-binding
subjects:
  - kind: Group
    name: sre
    apiGroup: rbac.authorization.k8s.io
roleRef:
  kind: ClusterRole
  name: node-reader
  apiGroup: rbac.authorization.k8s.io
```

Ressources non namespacées accessibles uniquement via ClusterRole : `nodes`, `persistentvolumes`, `namespaces`, `storageclasses`, `clusterroles`, `mutatingwebhookconfigurations`.

## Commandes utiles

```bash
# Voir les rôles et bindings
kubectl get roles,rolebindings -A
kubectl get clusterroles,clusterrolebindings
kubectl describe rolebinding deploy-reader-binding -n production

# Voir les permissions d'un objet
kubectl auth can-i --list -n production                     # pour soi
kubectl auth can-i --list --as=system\:serviceaccount\:ci\:ci-bot -n production

# Vérifier une permission précise
kubectl auth can-i delete pods -n production
kubectl auth can-i create deployments --as=alice -n production
kubectl auth can-i '*' '*' --as=alice                       # tout savoir sur tout

# Simuler une action sans l'exécuter
kubectl auth can-i create secrets --as=system\:serviceaccount\:production\:ci-bot

# Générer un squelette de Role
kubectl create role deploy-reader --verb=get,list,watch --resource=deployments -n production --dry-run=client -o yaml
kubectl create rolebinding test --role=deploy-reader --serviceaccount=ci\:ci-bot -n production --dry-run=client -o yaml

# Auditer les permissions excessives
kubectl get clusterrolebinding -o json | grep -E '"name"|system\:masters' | head -30
```

## Rôles système et bonnes pratiques

Rôles intégrés à connaître : `cluster-admin` (tout, à éviter hors cas d'urgence), `admin` (tout dans un namespace), `edit`, `view`.

- Principe du moindre privilège : commencer par `view`, ajouter seulement les verbs manquants, mesurer avec `kubectl auth can-i`.
- Un ClusterRoleBinding vers `cluster-admin` est le signal d'un cluster mal gouverné : à auditer en priorité.
- Les groupes (subject `kind: Group`) viennent de l'authentification (OIDC, certificats). `system:masters` est le groupe administrateur inamovible du serveur API.
- Le RBAC ne s'applique pas aux utilisateurs du groupe `system:masters` : un cluster-admin est au-dessus de toute vérification.
- Préférer les ServiceAccounts nommées par usage (`ci-bot`, `monitoring`) plutôt que par équipe : les bindings se lisent mieux à l'audit.
- Nommer les roles par intention (`deploy-reader`, `secret-manager`) plutôt que par technique (`role-1`).

## Pièges courants

- Un RoleBinding qui référence un ClusterRole fonctionne : les permissions du ClusterRole sont restreintes au namespace du binding. C'est le pattern à privilégier, pas une erreur.
- Le pluriel est obligatoire dans `resources` : `deployment` ne fonctionne pas, l'erreur est silencieuse (la règle existe mais ne matche rien).
- `verbs: ["get"]` sur `secrets` permet de lire le contenu d'un secret nommé précisément ; `list` sans `resourceNames` donne accès à tous les secrets du namespace, y compris les tokens des ServiceAccounts.
- Oublier `pods/log` : un utilisateur peut `get` un Pod mais ne pas voir ses logs, situation déroutante au premier débogage.
- Oublier `pods/exec` pour kubectl exec : le `create` sur `pods/exec` est nécessaire, pas le `get`.
- Un ServiceAccount supprimé : ses tokens sont invalidés, mais les RoleBindings qui le référencent restent (sujet fantôme). Auditer les bindings vers des ServiceAccounts inexistantes.
- ClusterRoleBinding d'un rôle destiné à être namespacé : donne les permissions partout. Vérifier le sens avant chaque `ClusterRoleBinding`.
- L'annotation `rbac.authorization.kubernetes.io/autoupdate: true` sur les ClusterRoles système : les rôles par défaut sont recréés automatiquement par le control plane. Ne pas les modifier à la main.

## Références

- https://kubernetes.io/docs/reference/access-authn-authz/rbac/
- https://kubernetes.io/docs/reference/access-authn-authz/authorization/
- https://kubernetes.io/docs/tasks/configure-pod-container/configure-service-account/
