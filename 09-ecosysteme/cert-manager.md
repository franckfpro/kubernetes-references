# cert-manager

## Contexte

cert-manager automatise les certificats TLS dans Kubernetes : demande, émission, stockage dans des Secrets et renouvellement. Il s'appuie sur des issuers (Autorités de certification) : Let's Encrypt (ACME), CA interne, self-signed. L'objet utilisateur est le Certificate ; le reste (Order, Challenge, Request) est un détail du moteur à connaître pour déboguer.

## Installation

```bash
kubectl apply -f https://github.com/cert-manager/cert-manager/releases/latest/download/cert-manager.yaml
kubectl get pods -n cert-manager     # cert-manager, webhook, cainjector
kubectl get clusterissuers           # vide au départ, à configurer ensuite
```

## Issuers et ClusterIssuers

Un Issuer est namespacé, un ClusterIssuer est global. En pratique, on configure des ClusterIssuers et on les référence de partout.

### Let's Encrypt (ACME HTTP-01)

```yaml
apiVersion: cert-manager.io/v1
kind: ClusterIssuer
metadata:
  name: letsencrypt-prod
spec:
  acme:
    server: https://acme-v02.api.letsencrypt.org/directory
    email: admin@example.com
    privateKeySecretRef:
      name: letsencrypt-prod-account-key
    solvers:
      - http01:
          ingress:
            class: nginx            # le solver crée des Ingress temporaires
```

Challenge HTTP-01 : Let's Encrypt rejoint un chemin `/.well-known/acme-challenge/` sur le domaine public. Exige que le domaine soit joignable sur Internet.

### Let's Encrypt (ACME DNS-01)

```yaml
apiVersion: cert-manager.io/v1
kind: ClusterIssuer
metadata:
  name: letsencrypt-prod-dns
spec:
  acme:
    server: https://acme-v02.api.letsencrypt.org/directory
    email: admin@example.com
    privateKeySecretRef:
      name: letsencrypt-prod-dns-key
    solvers:
      - dns01:
          route53:                # ou cloudflare, gcp, azure...
            region: eu-west-1
      selector:
        dnsZones:
          - example.com
```

DNS-01 : cert-manager pose un enregistrement TXT dans la zone DNS, via les credentials du fournisseur. Requis pour les wildcards (`*.example.com`) et pour les domaines non exposés. Nécessite un Secret de credentials et une politique RBAC cloud adaptée.

### CA interne

```yaml
apiVersion: cert-manager.io/v1
kind: ClusterIssuer
metadata:
  name: internal-ca
spec:
  ca:
    secretName: internal-ca-key     # Secret créé et sécurisé par l'admin (clé privée de la CA)
```

Pour les domaines internes non joignables depuis Internet, ou les certificats de service (webhook mTLS, etcd). Les clients doivent faire confiance à la CA : distribuer le certificat racine dans les ConfigMaps des applications, ou injecter par cainjector.

## Certificats

### Déclaratif

```yaml
apiVersion: cert-manager.io/v1
kind: Certificate
metadata:
  name: monapp-tls
  namespace: production
spec:
  secretName: monapp-tls          # le Secret qui recevra cert et clé
  duration: 2160h                 # 90 jours
  renewBefore: 360h               # renouvellement 15 jours avant expiration
  subject:
    organizations: [Example]
  privateKey:
    rotationPolicy: Always
  dnsNames:
    - monapp.example.com
  issuerRef:
    name: letsencrypt-prod
    kind: ClusterIssuer
```

### Via annotation sur un Ingress (pattern le plus courant)

```yaml
metadata:
  annotations:
    cert-manager.io/cluster-issuer: letsencrypt-prod
spec:
  tls:
    - hosts:
        - monapp.example.com
      secretName: monapp-tls      # cert-manager le crée et le renouvelle
```

Cert-manager détecte l'annotation et crée le Certificate implicitement. Pratique, mais la forme déclarative explicite reste préférable pour les cas complexes (wildcards, DNS-01).

## Commandes utiles

```bash
# Suivre les certificats
kubectl get certificates -A
kubectl get certificate monapp-tls -n production
kubectl describe certificate monapp-tls -n production

# Le pipeline ACME : Orders et Challenges
kubectl get orders, challenges -n production
kubectl describe challenge <name> -n production    # message d'erreur du solver

# Vérifier le Secret généré
kubectl get secret monapp-tls -n production -o jsonpath='{.type}'   # kubernetes.io/tls
kubectl get secret monapp-tls -n production -o jsonpath='{.data.tls\.crt}' | base64 -d | openssl x509 -noout -dates -subject -ext subjectAltName

# Forcer un renouvellement
kubectl annotate certificate monapp-tls -n production cert-manager.io/issue-temporary-certificate=true --overwrite
# ou supprimer le Secret : cert-manager recrée le certificat
kubectl delete secret monapp-tls -n production

# Logs du contrôleur
kubectl logs -n cert-manager deploy/cert-manager | grep -i error

# Auditer les certificats et leurs échéances
kubectl get certificates -A \
  -o custom-columns='NS:.metadata.namespace,NAME:.metadata.name,READY:.status.conditions[-1].status,EXPIRY:.status.notAfter'
```

## Renouvellement et rotation

- Le Certificate suit la fenêtre `renewBefore` : cert-manager renouvelle automatiquement, généralement sans interruption (le Secret est mis à jour, le contrôleur qui le consomme le recharge).
- Un Ingress qui monte le Secret TLS : nginx relit le fichier automatiquement (montage de volume Secret, mise à jour par kubelet). Un Pod qui lit le Secret au démarrage a besoin d'un reload applicatif ou d'un restart.
- `privateKey.rotationPolicy: Always` : nouvelle clé à chaque renouvellement, plutôt que réutilisation.
- Le renouvellement échoue en silence : surveiller les conditions `Ready=False` des Certificates via une alerte (kube-state-metrics, cert-manager-exporter).

## Wildcards et pièges DNS

Le wildcard `*.example.com` exige DNS-01 : HTTP-01 ne peut pas prouver la possession de tous les sous-domaines. Il exige aussi que la zone DNS soit gérée par un provider supporté par cert-manager, avec des credentials à périmètre réduit (limités à la zone concernée).

## Pièges courants

- Domaine non joignable depuis Internet avec HTTP-01 : le Challenge reste en `pending`, l'erreur est visible dans `kubectl describe challenge`. Passer en DNS-01 ou exposer temporairement.
- Rate limit de Let's Encrypt : 5 certificats par domaine enregistré et par semaine, 50 par domaine exact. En dev, utiliser l'environnement de staging (`acme-staging-v02.api.letsencrypt.org/directory`), dont le certificat n'est pas reconnu par les navigateurs mais suffit aux tests.
- Le Secret `monapp-tls` créé à la main par un admin : cert-manager le considère comme un Secret de Certificate et le remplace au prochain renouvellement, ou échoue si le Certificate n'existe pas. Passer par des Certificates, pas des Secrets manuels.
- Le solver Ingress temporaire cible le mauvais ingressClass (annotation ou `class:` mal réglé) : le Challenge reste pending, Let's Encrypt ne voit jamais le chemin de validation. Vérifier le ingressClass exact du contrôleur.
- Durée de vie trop courte sans `renewBefore` adapté : un certificat de 24 h avec renewBefore 1 h s'apprête à expirer avant renouvellement en cas d'incident cert-manager.
- ClusterIssuer référencé mais inexistant (typographie, mauvais namespace) : le Certificate reste en `Ready=False` avec un event explicite. `kubectl get clusterissuers` en premier réflexe.
- Les credentials DNS (Secret du solver) dans le mauvais namespace : cert-manager les cherche dans son namespace, pas dans celui du Certificate.
- Rotation des clés de la CA interne sans cainjector : les webhooks et clients en mTLS cassent au renouvellement. Laisser cainjector propager la CA (annotation `cert-manager.io/inject-ca-from`).
- Cert-manager n'écrit pas dans Git : le Secret TLS change sans trace dans les manifests. Pour un rollback vers un état antérieur, le certificat courant reste celui émis le jour J.

## Références

- https://cert-manager.io/docs/
- https://cert-manager.io/docs/configuration/acme/
- https://cert-manager.io/docs/concepts/certificate/
- https://cert-manager.io/docs/tutorials/getting-started-with-lets-encrypt/
