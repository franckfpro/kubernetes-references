# Admission webhooks

## Contexte

Chaque requête d'écriture vers l'API passe par une chaîne d'admission après l'authentification et l'autorisation. Les admission webhooks sont des points d'extension HTTP : le serveur API appelle un service externe qui peut modifier l'objet (mutating) ou le rejeter (validating). C'est le mécanisme derrière cert-manager (injection de CA), istio (injection du sidecar), Kyverno, OPA Gatekeeper et Pod Security.

## La chaîne d'admission

```text
Requête (kubectl apply, controlleur, opérateur)
  │
  ├─ Authentification  : qui êtes-vous
  ├─ Autorisation      : avez-vous le droit
  ├─ Schema validation : le YAML est-il valide
  │
  ├─ Mutating webhooks    : modifie l'objet, dans l'ordre des configurations
  ├─ Validating webhooks  : accepte ou rejette, aucune modification
  │
  └─ Persistance dans etcd
```

Deux types de webhooks :

- Mutating : patch de l'objet (injection de sidecar, labels par défaut, limites). Exécutés avant les validating.
- Validating : jugement binaire accept/reject avec un message d'erreur. Exécutés après tous les mutations, donc ils voient l'objet final.

## Manifest de référence

```yaml
apiVersion: admissionregistration.k8s.io/v1
kind: MutatingWebhookConfiguration
metadata:
  name: sidecar-injector
webhooks:
  - name: injecteur.example.com
    admissionReviewVersions: ["v1"]
    sideEffects: None                 # None, NoneOnDryRun ou Some
    timeoutSeconds: 5                 # 1 à 30 s
    failurePolicy: Fail               # Fail ou Ignore
    matchPolicy: Equivalent
    objectSelector:
      matchLabels:
        sidecar-injection: enabled
    namespaceSelector:
      matchLabels:
        admission-webhook: enabled
    rules:
      - operations: ["CREATE"]
        apiGroups: [""]
        apiVersions: ["v1"]
        resources: ["pods"]
        scope: Namespaced
    clientConfig:
      service:
        name: sidecar-injector
        namespace: webhook-system
        path: /mutate
      caBundle: <CA encodé base64>
```

Champs déterminants :

- `failurePolicy: Fail` : si le webhook ne répond pas, la requête est rejetée. Plus sûr, mais un webhook tombé bloque tout ce qu'il sélectionne. `Ignore` fait l'inverse.
- `namespaceSelector` et `objectSelector` : réduisent le périmètre d'impact. À renseigner systématiquement : un webhook mal ciblé ralentit ou bloque tout le cluster.
- `timeoutSeconds` : au-delà, la requête échoue si `failurePolicy: Fail`. Un webhook lent est un webhook bloquant.
- `sideEffects: None` : garantit que les dry-run et les retries sont sûrs. Champ obligatoire.
- `admissionReviewVersions` : versions du protocole supportées par le webhook.
- `rules.resources` : limiter au strict nécessaire (`pods`, `deployments`). Laisser `*` est une source d'effets de bord massifs.

## Exemple d'appel : le côté serveur

Le webhook reçoit un AdmissionReview et renvoie un AdmissionResponse :

```json
{
  "apiVersion": "admission.k8s.io/v1",
  "kind": "AdmissionReview",
  "request": {
    "uid": "abc-123",
    "kind": {"group": "", "version": "v1", "kind": "Pod"},
    "operation": "CREATE",
    "object": {"metadata": {"name": "mon-pod"}, "spec": {}}
  }
}
```

```json
{
  "apiVersion": "admission.k8s.io/v1",
  "kind": "AdmissionReview",
  "response": {
    "uid": "abc-123",
    "allowed": true,
    "patchType": "JSONPatch",
    "patch": "W3sib3AiOiJhZGQiL..."
  }
}
```

## Cas pratique : injection de CA avec cert-manager

Le point le plus délicat d'un webhook est la confiance TLS : le serveur API doit faire confiance au certificat du webhook. cert-manager automatise le renouvellement :

```yaml
apiVersion: admissionregistration.k8s.io/v1
kind: ValidatingWebhookConfiguration
metadata:
  name: mon-webhook
  annotations:
    cert-manager.io/inject-ca-from: webhook-system/mon-webhook-cert
```

```yaml
apiVersion: cert-manager.io/v1
kind: Certificate
metadata:
  name: mon-webhook-cert
  namespace: webhook-system
spec:
  secretName: mon-webhook-tls
  dnsNames:
    - mon-webhook.webhook-system.svc
  issuerRef:
    name: selfsigned-issuer
    kind: ClusterIssuer
```

Sans cela, le `caBundle` doit être géré à la main et renouvelé à chaque rotation de certificat, cause classique de webhooks silencieusement cassés.

## Commandes utiles

```bash
# Voir les webhooks installés et leur failurePolicy
kubectl get mutatingwebhookconfigurations
kubectl get validatingwebhookconfigurations
kubectl get mutatingwebhookconfigurations -o jsonpath='{range .items[*]}{.metadata.name}{"\t"}{.webhooks[*].failurePolicy}{"\n"}{end}'

# Voir la chaîne pour un objet précis (dry-run déclenche la chaîne réelle)
kubectl apply -f pod.yaml --dry-run=server

# Le message de rejet indique le webhook en cause
kubectl apply -f deployment.yaml
# Error from server (Forbidden): admission webhook "kyverno..." denied the request: ...

# Contourner temporairement (admin, à ne pas banaliser)
kubectl delete validatingwebhookconfiguration mon-webhook
kubectl patch mutatingwebhookconfiguration mon-webhook \
  --type=json -p='[{"op":"replace","path":"/webhooks/0/failurePolicy","value":"Ignore"}]'
```

## Design recommandé pour un webhook fiable

- Le webhook tourne en Deployment avec au moins 2 réplicas répartis (anti-affinité), derrière un Service.
- Un Pod webhook défaillant ne doit jamais rendre le cluster inutilisable : `failurePolicy: Fail` est justifié seulement pour des règles de sécurité strictes.
- Exclure le namespace du webhook lui-même de son propre périmètre (`namespaceSelector`), sinon une mise à jour du webhook peut créer un interblocage où son Pod ne peut plus démarrer car le webhook (lui-même tombé) rejette sa création.
- Répondre en moins de 2 secondes ; au-delà, les retries du serveur API aggravent la latence de tous les applies.
- `matchPolicy: Equivalent` pour tolérer les évolutions de versions d'API.
- Les erreurs du webhook doivent être observables : logs structurés, métriques de latence, alerte sur le taux de rejets.

## Pièges courants

- `failurePolicy: Fail` sur un webhook trop large (`resources: ["*"]`, pas de selectors) : un seul Pod webhook tombé bloque tous les applies, tous les déploiements, tous les rollouts. C'est l'incident de cluster n°1 lié aux webhooks.
- Un webhook qui cible sa propre ressource (ex : un webhook sur les deployments qui déploie son propre Deployment) : interblocage au moment de la mise à jour. Toujours exclure le namespace du webhook via `namespaceSelector`.
- `caBundle` expiré : le webhook est joignable mais la confiance TLS échoue, toutes les requêtes ciblées sont rejetées avec une erreur TLS opaque côté client. Automatiser avec cert-manager.
- L'ordre des mutating webhooks n'est pas garanti entre plusieurs MutatingWebhookConfigurations : ne jamais compter sur une mutation antérieure pour valider une autre.
- Un webhook qui mutait hier et ne mute plus (pod tombé, règle resserrée) ne produit pas d'erreur : les Pods se créent sans sidecar, sans limite, en silence. Surveiller le taux de mutation.
- Les webhooks ne voient pas les objets déjà persistés : ils ne corrigeront jamais les ressources existantes, seulement les nouvelles requêtes. Prévoir une passe de remédiation.
- Supprimer les configurations de webhook d'un outil (Kyverno, cert-manager) pour "réparer" un cluster bloque parfois encore davantage : ces outils recréent les configurations dès que leur pod redémarre. Désactiver proprement via l'outil, pas en supprimant les CRD de webhook.

## Références

- https://kubernetes.io/docs/reference/access-authn-authz/extensible-admission-controllers/
- https://kubernetes.io/docs/reference/access-authn-authz/admission-controllers/
- https://cert-manager.io/docs/concepts/ca-injection/
