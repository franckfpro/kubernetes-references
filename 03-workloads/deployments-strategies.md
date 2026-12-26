# Deployments et stratégies de mise à jour

## Contexte

Un Deployment gère l'évolution des Pods d'une application sans état : il crée des ReplicaSets pour chaque révision et orchestre la transition de l'ancienne version vers la nouvelle. Choisir une stratégie de déploiement revient à décider comment remplacer une version en production par la suivante sans casser le service.

Cette page couvre le socle Kubernetes (Deployment, rolling update, recreate), les stratégies construites par-dessus (blue-green, canary, A/B testing, shadow, feature flags, progressive delivery), une matrice de décision et le point dur du sujet : les migrations de base de données avec le pattern expand-contract.

## Anatomie du Deployment

```yaml
apiVersion: apps/v1
kind: Deployment
metadata:
  name: mon-app
  annotations:
    kubernetes.io/change-cause: "v1.5.0 : image et limites CPU"
spec:
  replicas: 6
  revisionHistoryLimit: 10          # nombre d'anciens ReplicaSets conservés pour rollback
  minReadySeconds: 30               # un Pod doit rester Ready 30 s avant de compter
  progressDeadlineSeconds: 600      # au-delà : statut Progressing=False (échec de rollout)
  strategy:
    type: RollingUpdate
    rollingUpdate:
      maxSurge: 25%                 # Pods supplémentaires acceptés pendant le rollout
      maxUnavailable: 25%           # Pods indisponibles tolérés pendant le rollout
  selector:
    matchLabels:
      app: mon-app
  template:
    metadata:
      labels:
        app: mon-app
    spec:
      containers:
        - name: web
          image: registry.example.com/mon-app:1.5.0
          readinessProbe:           # indissociable d'un rollout fiable
            httpGet:
              path: /healthz
              port: 8080
            initialDelaySeconds: 5
            periodSeconds: 10
```

Rôles clés des champs :

- `minReadySeconds` : le seul frein réel au rollout. Sans lui, un Pod qui devient Ready puis crash 5 secondes plus tard a déjà permis d'en lancer d'autres. Le mettre à une valeur supérieure au temps de démarrage nominal.
- `progressDeadlineSeconds` : après ce délai sans progression, le Deployment passe en échec, ce qui déclenche les alertes ArgoCD/Flux. Défaut 600 s.
- `maxSurge` / `maxUnavailable` : en nombre ou en pourcentage, 25 % chacun par défaut. Ils ne peuvent pas valoir zéro simultanément, sinon le contrôleur n'a aucune marge pour progresser. Pour les applications qui exigent une capacité constante : `maxSurge: 1`, `maxUnavailable: 0`.
- `revisionHistoryLimit` : 10 par défaut. Réduire pour alléger etcd, garder assez pour revenir en arrière.

## Stratégies natives

### RollingUpdate (défaut)

Remplacement progressif par petits lots. Le contrôleur crée un nouveau ReplicaSet, monte ses réplicas, descend l'ancien, au rythme des deux bornes, jusqu'à ce que toute la flotte tourne en nouvelle version.

```yaml
strategy:
  type: RollingUpdate
  rollingUpdate:
    maxSurge: 1
    maxUnavailable: 0   # capacité toujours complète, un peu plus lent
```

Sans interruption, à condition que l'application supporte deux versions côte à côte pendant la transition. Faiblesse : pendant le rollout, les utilisateurs frappent indifféremment l'ancienne ou la nouvelle version, et le rollback consiste à relancer un rolling update inverse, ce qui prend du temps.

### Recreate

Tous les Pods sont tués avant que les nouveaux démarrent : coupure totale, mais aucune période à deux versions en parallèle, donc aucun risque de comportement mixte ni de contrainte de compatibilité.

```yaml
strategy:
  type: Recreate
```

À réserver aux applications non critiques, aux environnements de test, ou aux cas où une migration lourde interdit de toute façon la cohabitation de deux versions (schéma incompatible, port identique avec état local).

## Stratégies construites par-dessus

Kubernetes ne fournit pas blue-green, canary ni shadow nativement : ce sont des patterns de construction.

### Blue-green

Deux environnements complets et identiques : le bleu sert la production, le vert reçoit la nouvelle version. Une fois le vert validé sans trafic réel, un Service ou un Ingress bascule 100 % du trafic d'un seul coup. L'ancien reste allumé quelques heures, prêt à reprendre le service.

```yaml
# Deployments : mon-app-blue (v1) et mon-app-green (v2), le Service cible l'un des deux
kind: Service
spec:
  selector:
    app: mon-app
    version: blue      # bascule : changer blue en green
```

Avantages : rollback instantané (rebasculer le selector, sans reconstruire ni redémarrer), bascule atomique sans fenêtre où deux versions servent le même utilisateur. Contraintes : coût d'infrastructure doublé pendant la fenêtre de cohabitation, migrations de base de données rétrocompatibles obligatoires.

### Canary

Un Deployment principal et un Deployment canary avec le même label de Service. La nouvelle version est exposée à un petit pourcentage du trafic réel, typiquement 5 %, pendant qu'on surveille les métriques (taux d'erreurs HTTP, latence p99, saturation). Si tout va bien, on élargit par paliers : 5, 25, 50, puis 100 %. Au moindre signal négatif, on annule et le rayon d'impact reste minuscule.

```yaml
# Service unique, deux Deployments :
# mon-app : replicas 9 (stable)
# mon-app-canary : replicas 1 (~10 % du trafic)
# Le canary reçoit le même readinessProbe, même labels de Service
```

Approche fine avec Argo Rollouts (extrait) :

```yaml
apiVersion: argoproj.io/v1alpha1
kind: Rollout
spec:
  strategy:
    canary:
      steps:
        - setWeight: 5
        - pause: { duration: 5m }
        - setWeight: 25
        - pause: { duration: 10m }
        - analysis:
            templates:
              - templateName: error-rate-check
```

Le canary exige un routage fin du trafic (service mesh ou Ingress/Gateway capable de pondérer) et une observabilité capable de dire en quelques minutes si la nouvelle version se comporte bien. Sans métriques fiables, un canary n'est qu'un rolling update déguisé.

### A/B testing

Techniquement proche du canary, mais l'objectif est radicalement différent : on ne cherche pas à valider qu'une version ne régresse pas, on cherche à savoir quelle variante fonctionnelle performe le mieux. On route des cohortes (par pays, par segment, par tirage aléatoire) vers des variantes A et B, par exemple deux libellés de bouton d'achat.

Distinction à retenir :

- Canary : métriques système, décision technique de mise en production, conclusion en minutes.
- A/B testing : métriques business (taux de conversion, panier moyen), décision produit, durée en semaines pour atteindre une significativité statistique.

Confondre les deux mène à de mauvaises décisions : on ne coupe pas une variante parce qu'elle a 0,1 % d'erreurs en plus, on la coupe parce qu'elle convertit moins bien.

### Shadow / dark traffic

Dupliquer le trafic de production vers la nouvelle version sans jamais renvoyer ses réponses aux utilisateurs. La v1 répond réellement, la v2 reçoit une copie des requêtes et travaille dans l'ombre. On compare réponses et performances sur du trafic réel sans exposer un seul client.

Idéal pour valider une réécriture lourde (moteur de recommandation, refonte de service) : vérifier que la v2 tient la charge de production avant de lui confier du trafic.

Piège majeur : les écritures. Une requête dupliquée qui déclenche un débit de carte, un envoi d'email ou une insertion en base provoque des effets de bord réels en double. Se limiter aux appels en lecture seule, ou rediriger les écritures de la v2 vers une base isolée ou des mocks.

### Feature flags / dark launching

Des interrupteurs dans le code qui activent ou désactivent une fonctionnalité sans redéployer. Déployer du code et activer une fonctionnalité deviennent deux gestes distincts. On parle de dark launching quand une fonctionnalité est livrée en production éteinte, prête à être allumée pour une fraction d'utilisateurs.

Le gain porte sur le risque : on fusionne et déploye du code inachevé derrière un flag désactivé, on l'active pour 1 % des comptes internes puis pour tous d'un simple changement de configuration, et on l'éteint en secondes en cas de problème (rollback logique bien plus rapide qu'un redéploiement). Cela permet d'intégrer souvent sur des branches courtes, sans attendre qu'une fonctionnalité soit finie.

Avertissement : chaque flag est une dette technique en sursis. Un flag oublié multiplie les chemins d'exécution et rend le code illisible. Dater les flags, tracer qui les possède, les supprimer dès que la fonctionnalité est stabilisée.

### Progressive delivery

L'aboutissement automatisé du canary : déploiement canary, feature flags et rollback automatique piloté par l'analyse des métriques. Au lieu qu'un humain surveille un tableau de bord, un contrôleur applique une stratégie déclarative : il monte le trafic par paliers, interroge Prometheus à chaque étape et annule tout seul si le taux d'erreur dépasse le seuil.

Deux outils pilotent ce genre de rollout sur Kubernetes :

- Argo Rollouts : ressource Rollout personnalisée qui remplace le Deployment ou le référence par son champ `workloadRef`, avec paliers (`setWeight`, `pause`) et requêtes d'analyse déclarés dans la ressource. Naturel si on est déjà sur ArgoCD et le GitOps.
- Flagger : approche inverse, il pilote les Deployments existants sans changer les manifestes, en s'appuyant sur un service mesh ou un Ingress pour répartir le trafic. S'intègre bien avec Flux.
- Spinnaker (mention) : plus lourd et multi-cloud, blue-green et canary analysis automatisé via son composant Kayenta, pour des besoins de déploiement complexes.

Ces outils se branchent en aval d'un pipeline CI/CD qui construit et teste l'artefact avant de déclencher le rollout.

## Matrice de décision

Aucune stratégie n'est universellement supérieure. Le choix dépend de cinq questions : quel downtime puis-je tolérer, quelle vitesse de rollback m'est nécessaire, quel coût d'infrastructure puis-je payer, mon application est-elle avec état (stateful) ou sans état, et quelle observabilité ai-je réellement en place.

| Stratégie | Downtime | Rollback | Coût infra | Stateful | Observabilité requise |
| --- | --- | --- | --- | --- | --- |
| Recreate | Oui | Lent | Faible | Toléré | Faible |
| Rolling update | Non | Moyen | Faible | Sensible | Moyenne |
| Blue-Green | Non | Instantané | Doublé | Sensible | Moyenne |
| Canary | Non | Rapide | Modéré | Sensible | Élevée |
| Progressive delivery | Non | Automatique | Modéré | Sensible | Très élevée |

Lecture en filtre, de la contrainte la plus forte vers la plus faible :

- Outil interne sans enjeu : recreate nocturne.
- API publique standard : rolling update, le défaut Kubernetes.
- Service critique avec exigence de rollback en secondes : blue-green malgré son coût.
- Produit à fort trafic avec observabilité mature : canary, puis progressive delivery.

Ces choix se mesurent ensuite avec les métriques DORA, notamment la fréquence de déploiement et le taux d'échec des changements.

## Le point dur : migrations de base de données

On ne rollback pas une base de données comme on rollback un conteneur. Si la nouvelle version supprime une colonne et qu'il faut revenir en arrière, l'ancienne version cherchera une colonne qui n'existe plus. Toute stratégie sans interruption suppose donc que l'ancienne et la nouvelle version du code coexistent avec le même schéma pendant la transition. La solution : rendre chaque changement rétrocompatible avec le pattern expand-contract, aussi nommé parallel change. Chaque étape est livrée dans un déploiement distinct.

1. Expand : ajouter le nouveau sans toucher à l'ancien. Pour renommer une colonne `email` en `contact_email`, créer `contact_email` à côté, sans supprimer `email`. Le schéma accepte désormais les deux versions du code.
2. Migrate : déployer un code compatible qui écrit dans les deux colonnes et lit la nouvelle, puis copier les données existantes de `email` vers `contact_email`. L'ancienne et la nouvelle version tournent sans se casser.
3. Contract : une fois toutes les instances passées en nouvelle version et les données migrées, un déploiement ultérieur supprime enfin la colonne `email` devenue inutile. C'est la seule étape qui supprime quelque chose.

Règle à retenir : ne jamais faire une modification destructive dans le même déploiement que le code qui en dépend. Un renommage, une suppression de colonne ou un changement de type se découpent toujours en plusieurs déploiements successifs, chacun rétrocompatible avec le précédent. C'est cette discipline qui rend réellement possibles le blue-green et le canary, car elle garantit qu'un rollback applicatif ne rencontre jamais un schéma incompatible.

## Commandes de pilotage

```bash
# Suivre et contrôler un rollout
kubectl rollout status deploy/mon-app --timeout=120s
kubectl rollout history deploy/mon-app
kubectl rollout restart deploy/mon-app          # rotation sans changement d'image
kubectl rollout undo deploy/mon-app
kubectl rollout undo deploy/mon-app --to-revision=3
kubectl rollout pause deploy/mon-app            # cumuler plusieurs changements
kubectl resume deploy/mon-app

# Mettre à jour l'image proprement
kubectl set image deploy/mon-app web=registry.example.com/mon-app:1.5.1

# Diagnostiquer un rollout bloqué
kubectl get rs                                  # un RS avec desired > ready
kubectl describe deploy mon-app                 # conditions Progressing, Available
kubectl get events --field-selector involvedObject.kind=Pod | tail -20
```

Note sur le rollback : `kubectl rollout undo` demande de revenir à une révision antérieure du Deployment ; il ne restaure pas les données et n'établit pas que le service métier est de nouveau correct. Si l'ancienne version ne peut pas lire le schéma actuel de la base, une réversion applicative peut aggraver l'incident. Une procédure de retour arrière utile précise le signal de déclenchement (seuil mesurable sur une durée donnée), qui décide, les prérequis (révision disponible dans l'historique, compatibilité avec le schéma actuel), la commande adaptée à l'environnement, la vérification fonctionnelle après l'opération (pas seulement des pods Running) et la condition d'escalade. Elle se répète régulièrement en préproduction, comme une sauvegarde ne vaut que si sa restauration est testée.

## Choréographie d'un rollout réussi

1. Une readinessProbe correcte : sans elle, un Pod qui écoute trop tôt reçoit du trafic et échoue ; l'ancienne version reste le filet.
2. `minReadySeconds` calé sur le temps de démarrage réel.
3. `maxUnavailable: 0` si la capacité doit rester constante.
4. `revisionHistoryLimit` suffisant pour revenir en arrière.
5. Annotation `change-cause` à chaque changement pour l'historique lisible.
6. Vérifier `kubectl rollout status` dans le pipeline de déploiement, pas seulement le code de retour de `kubectl apply`.

## Anti-patterns

- Big Bang le vendredi : déployer une grosse mise à jour en fin de semaine sans stratégie progressive concentre le risque au pire moment. L'équipe part, l'astreinte hérite d'un incident sans contexte, le rollback attend le lundi. Déployer tôt dans la journée et tôt dans la semaine, quand les personnes qui ont écrit le code sont encore là.
- Canary sans métriques : router 5 % du trafic puis élargir au feeling, sans seuil d'erreur ni de latence défini, n'est pas un canary. C'est un rolling update lent qui donne une fausse impression de sécurité.
- Rollback non testé : documenter une procédure de retour arrière qu'on n'a jamais exécutée. Le jour de l'incident, on découvre que le rollback casse la base, qu'une migration est irréversible, ou que la commande a changé.

## Pièges courants

- `kubectl apply` retourne 0 même si le rollout échoue ensuite : dans une CI, toujours enchaîner sur `kubectl rollout status --timeout`.
- Un Deployment de 1 réplica avec `maxUnavailable: 25%` arrondit vers le bas à 0 Pod indisponible, sauf si `maxSurge` est aussi à 0 : le Pod est alors détruit avant recréation, coupure brève garantie. Ne jamais laisser les deux à 0.
- Modifier le template d'un Pod directement (`kubectl edit pod`) est écrasé par le Deployment : ne modifier que le Deployment.
- Le champ `spec.selector` d'un Deployment est immuable après création : le changer exige de supprimer et recréer le Deployment.
- `imagePullPolicy: Always` implicite quand le tag est `latest` : des Pods à versions mixtes après un simple redémarrage. Pinner les tags.
- Les configurations applicatives montées via ConfigMap ne déclenchent pas de rollout automatique : utiliser un hash de nom (générateurs kustomize) ou `kubectl rollout restart` explicitement.
- Un crash-loop au démarrage fait tourner le rollout en échec silencieux pendant 600 s : régler `progressDeadlineSeconds` et alerter sur la condition `Progressing=False`.

## Références

- https://kubernetes.io/docs/concepts/workloads/controllers/deployment/
- https://kubernetes.io/docs/concepts/workloads/controllers/deployment/#strategy
- https://kubernetes.io/docs/reference/kubectl/generated/kubectl_rollout/kubectl_rollout_undo/
- https://argoproj.github.io/argo-rollouts/
- https://flagger.docs.devops.io/
- https://martinfowler.com/bliki/FeatureToggle.html
- https://martinfowler.com/articles/evodb.html (pattern expand-contract, section Parallel Change)
