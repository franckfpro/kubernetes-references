# Secrets et ConfigMaps

## Contexte

Ces deux objets injectent de la configuration dans les Pods sans reconstruire les images. Le ConfigMap porte la configuration non sensible, le Secret les données sensibles. Point essentiel : par défaut, un Secret est encodé en base64, pas chiffré. Sa sécurité repose sur le RBAC, le chiffrement d'etcd et les pratiques d'exposition.

## ConfigMap

### Création

```bash
# Depuis des littéraux
kubectl create configmap app-config \
  --from-literal=LOG_LEVEL=info \
  --from-literal=API_URL=https://api.example.com

# Depuis un fichier
kubectl create configmap app-config --from-file=config.yaml
kubectl create configmap app-config --from-file=conf/       # tous les fichiers du dossier

# Le manifest équivalent
kubectl create configmap app-config --from-literal=LOG_LEVEL=info --dry-run=client -o yaml > configmap.yaml
```

```yaml
apiVersion: v1
kind: ConfigMap
metadata:
  name: app-config
data:
  LOG_LEVEL: "info"
  config.yaml: |
    server:
      port: 8080
    logging:
      level: info
binaryData:
  favicon.png: <base64>
immutable: false      # true : fige la ConfigMap, économise etcd (Kubernetes >= 1.21)
```

### Exposition dans un Pod

```yaml
# En variables d'environnement
env:
  - name: LOG_LEVEL
    valueFrom:
      configMapKeyRef:
        name: app-config
        key: LOG_LEVEL
envFrom:                      # toutes les clés d'un coup
  configMapRef:
    name: app-config

# En fichiers montés
volumeMounts:
  - name: config
    mountPath: /etc/app
    readOnly: true
volumes:
  - name: config
    configMap:
      name: app-config
      defaultMode: 0444
      items:                  # sélectionner et renommer des clés
        - key: config.yaml
          path: config.yaml
```

Choix : `envFrom` est simple mais expose tout et recharge mal ; le montage en fichiers est préféré pour les applications qui rechargent leur configuration à chaud.

## Secrets

### Types de Secrets

| Type | Usage |
|---|---|
| Opaque (défaut) | Données arbitraires |
| kubernetes.io/service-account-token | Token de ServiceAccount (géré par le cluster) |
| kubernetes.io/dockerconfigjson | Credentials de registre (imagePullSecrets) |
| kubernetes.io/tls | Certificat TLS (cert-manager, Ingress) |
| kubernetes.io/basic-auth | Authentification basique |

```bash
# Créations courantes
kubectl create secret generic db-credentials \
  --from-literal=username=admin --from-literal=password='s3cr3t'

kubectl create secret docker-registry regcred \
  --docker-server=registry.example.com \
  --docker-username=user --docker-password=pass

kubectl create secret tls monapp-tls \
  --cert=tls.crt --key=tls.key

# Utiliser dans un Pod : tirer les images d'un registre privé
spec:
  imagePullSecrets:
    - name: regcred
```

```yaml
apiVersion: v1
kind: Secret
metadata:
  name: db-credentials
type: Opaque
stringData:            # lisible, encodé automatiquement à l'application
  username: admin
  password: s3cr3t
# data:                # équivalent, mais valeurs déjà encodées en base64
#   password: czNjcjN0
```

Préférer `stringData` dans les manifests : évite de manipuler du base64 à la main, et le résultat stocké est identique.

### Exposition dans un Pod

```yaml
# Variable d'environnement
env:
  - name: DB_PASSWORD
    valueFrom:
      secretKeyRef:
        name: db-credentials
        key: password

# Montage en fichiers (recommandé : visible dans les fichiers, pas dans les logs des commandes)
volumeMounts:
  - name: db-cred
    mountPath: /etc/secrets
    readOnly: true
volumes:
  - name: db-cred
    secret:
      secretName: db-credentials
      defaultMode: 0400
```

## Mises à jour et propagation

Un ConfigMap ou Secret modifié est propargé aux volumes montés après un délai de synchronisation du kubelet (typiquement une minute). Deux exceptions notables :

- Montage avec `subPath` : jamais mis à jour automatiquement.
- Variables d'environnement : jamais mises à jour, le Pod doit être redémarré.

```bash
# Forcer un redémarrage pour prendre en charge la nouvelle config
kubectl rollout restart deployment mon-app
```

Avec kustomize, les générateurs (configMapGenerator, secretGenerator) ajoutent un hash au nom de la ressource : toute modification du contenu change le nom et déclenche un rolling update automatique. Voir la fiche kustomize.md.

## Sécurité réelle des Secrets

Encodé n'est pas chiffré : `echo <base64> | base64 -d` suffit. Les mesures qui donnent un vrai secret :

- Chiffrement d'etcd (EncryptionConfiguration) : chiffre les valeurs au repos.
- RBAC strict : `get`/`list` sur les Secrets uniquement pour les sujets qui en ont besoin, jamais de `list` sans raison.
- External secrets : la valeur n'est jamais dans etcd, uniquement dans un gestionnaire externe (HashiCorp Vault, AWS Secrets Manager, Azure Key Vault), injectée via des opérateurs (External Secrets Operator, Vault Agent).
- Chiffrement applicatif ou du stockage : KMS, enveloppe applicative.

```bash
# Décode une valeur (utile en débogage, sensibilité en début de chaîne)
kubectl get secret db-credentials -o jsonpath='{.data.password}' | base64 -d

# Chiffrement d'etcd activé ? (à vérifier sur le serveur API)
# flag --encryption-provider-config sur le kube-apiserver
```

### External Secrets Operator (aperçu)

```yaml
apiVersion: external-secrets.io/v1beta1
kind: ExternalSecret
metadata:
  name: db-credentials
spec:
  refreshInterval: 1h
  secretStoreRef:
    name: vault-backend
    kind: ClusterSecretStore
  target:
    name: db-credentials     # Secret Kubernetes créé et synchronisé
  data:
    - secretKey: password
      remoteRef:
        key: production/db
        property: password
```

## Commandes utiles

```bash
# Lister et inspecter
kubectl get configmaps -A
kubectl get secrets -A
kubectl get secret db-credentials -o yaml
kubectl get configmap app-config -o yaml
kubectl describe configmap app-config

# Décoder
kubectl get secret db-credentials -o jsonpath='{.data.password}' | base64 -d

# Vérifier la consommation dans un Pod
kubectl exec mon-app -- env | grep DB_
kubectl exec mon-app -- ls -la /etc/secrets
kubectl exec mon-app -- cat /etc/app/config.yaml

# Immutabilité (économie d'etcd sur les grosses configs)
kubectl patch configmap app-config -p '{"immutable"\:true}'
# Attention : rendre immuable est irréversible sans supprimer et recréer l'objet
```

## Pièges courants

- Croire que base64 protège : quiconque peut `get` le Secret décode la valeur. Sécuriser par RBAC et chiffrement d'etcd, pas par l'encodage.
- Oublier de retirer les variables d'environnement des logs applicatifs : un crash dump ou un `kubectl describe pod` peut exposer les valeurs via les commandes passées.
- `envFrom` avec un Secret contenant des clés aux noms invalides (tirets, majuscules mixtes) : les clés invalides sont ignorées silencieusement, la variable n'existe pas.
- Modifier un Secret monté en volume ne met pas à jour les variables d'environnement déjà injectées : la propagation ne touche que les fichiers.
- Limite de taille : 1 Mo par ConfigMap ou Secret. Au-delà, l'objet est refusé ; les gros binaires n'ont rien à faire dedans.
- Le nom d'une clé de ConfigMap/Secret doit être un nom de fichier valide : les clés avec des caractères spéciaux posent problème au montage.
- Secrets montés dans plusieurs Pods avec `subPath` : toute mise à jour est ignorée, les Pods gardent l'ancienne version jusqu'au redémarrage.
- Un Secret référencé mais inexistant : le Pod reste en `ContainerCreating` avec un événement `CreateContainerConfigError` explicite. Vérifier le nom et le namespace.
- `immutable: true` n'est pas réversible : modifier un objet immuable exige de le supprimer et le recréer, avec le risque de fenêtre de config manquante.
- Commits de Secrets dans Git (même dans des manifests Helm) : utiliser SOPS, SealedSecrets ou External Secrets. Une fois dans l'historique Git, un secret est compromis.

## Références

- https://kubernetes.io/docs/concepts/configuration/configmap/
- https://kubernetes.io/docs/concepts/configuration/secret/
- https://kubernetes.io/docs/tasks/inject-data-application/distribute-credentials-secure/
- https://external-secrets.io/
