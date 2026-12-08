# StorageClasses

## Contexte

Une StorageClass décrit une famille de stockage provisionnable : disque rapide, disque lent, NFS, stockage objet. Elle est le chaînon entre un PersistentVolumeClaim (la demande d'un utilisateur) et le volume réel créé par un provisionneur (le CSI driver). Sans elle, chaque PV doit être créé manuellement par un administrateur (provisionnement statique).

## Chaîne de provisionnement

```text
PVC (demande utilisateur)
   │  storageClassName: fast-ssd
   ▼
StorageClass (classe de stockage)
   │  provisioner: ebs.csi.aws.com
   │  parameters: type=gp3, iops=...
   ▼
PersistentVolume (volume réel)
   │  créé automatiquement par le CSI driver
   ▼
Pod (monte le volume via le PVC)
```

## Manifest de référence

```yaml
apiVersion: storage.k8s.io/v1
kind: StorageClass
metadata:
  name: fast-ssd
provisioner: ebs.csi.aws.com        # nom du CSI driver
reclaimPolicy: Delete               # Delete ou Retain
volumeBindingMode: WaitForFirstConsumer   # ou Immediate
allowVolumeExpansion: true
mountOptions:
  - noatime
parameters:                          # spécifiques au provisioner
  type: gp3
  iops: "6000"
  encrypted: "true"
```

Champs clés :

- `provisioner` : identifie le CSI driver qui créera les PV. C'est un nom réservé (ex : `ebs.csi.aws.com`, `disk.csi.azure.com`, `pd.csi.storage.gke.io`, `rancher.io/local-path` pour kind, `k8s.io/minikube-hostpath` pour minikube).
- `parameters` : interprétés par le provisioner, jamais par Kubernetes. Un paramètre erroné n'est signalé qu'à la création du PV, pas à l'application de la StorageClass.
- `reclaimPolicy` : ce qui advient du PV et du volume réel après suppression du PVC.
- `volumeBindingMode` : quand le PV est lié au PVC.
- `allowVolumeExpansion` : autorise l'agrandissement des PVC de cette classe.

## reclaimPolicy : Delete ou Retain

- `Delete` (défaut) : supprimer le PVC supprime le PV et le volume physique. Pratique mais dangereux : une commande `kubectl delete pvc` trop rapide détruit les données.
- `Retain` : le PV passe en `Released` et reste en place, à purger manuellement. Recommandé pour les données de production.

```bash
# Modifier la reclaimPolicy d'un PV existant (avant suppression du PVC)
kubectl patch pv pvc-abc123 -p '{"spec":{"persistentVolumeReclaimPolicy":"Retain"}}'
```

## volumeBindingMode

- `Immediate` : le PV est créé dès l'application du PVC, avant qu'un Pod ne le demande. Risque : sur un cluster multi-zones, le volume peut être créé dans une zone sans Pod, et le Pod ne pourra jamais s'y attacher.
- `WaitForFirstConsumer` (recommandé) : le PV est créé dans la zone du premier Pod qui utilise le PVC. Évite les mismatches de zones. Également nécessaire pour le resize basé sur l'usage.

## Agrandissement

```bash
# Condition : allowVolumeExpansion: true sur la StorageClass
kubectl patch pvc mon-pvc -n production -p '{"spec":{"resources":{"requests":{"storage":"200Gi"}}}}'
```

L'agrandissement se fait par augmentation, jamais en réduction. Selon le driver, le filesystem est étendu automatiquement ou exige le redémarrage du Pod. Vérifier l'avancement :

```bash
kubectl describe pvc mon-pvc          # événements Resizing, FileSystemResizeSuccessful
kubectl get pv                        # capacité mise à jour
```

## Défaut et priorité des classes

```bash
# La classe par défaut est utilisée par tout PVC sans storageClassName
kubectl get sc
kubectl get sc -o jsonpath='{range .items[*]}{.metadata.name}{"\t"}{.provisioner}{"\t"}{.metadata.annotations.storageclass\.kubernetes\.io/is-default-class}{"\n"}{end}'

# Définir la classe par défaut
kubectl patch storageclass fast-ssd -p '{"metadata":{"annotations":{"storageclass.kubernetes.io/is-default-class":"true"}}}'
```

Plusieurs classes typiques sur un cluster : rapide (base de données), standard (applications), lent et bon marché (sauvegardes, logs). La classe par défaut doit être prudente : c'est celle qui accueillera tous les PVC "au hasard".

## Commandes utiles

```bash
kubectl get sc
kubectl describe sc fast-ssd
kubectl get sc -o yaml fast-ssd

# Voir les PVC par classe
kubectl get pvc -A -o custom-columns='NS:.metadata.namespace,NAME:.metadata.name,CLASS:.spec.storageClassName,SIZE:.spec.resources.requests.storage'

# Voir les PV et leur statut
kubectl get pv
kubectl describe pv pvc-abc123

# Voir les CSI drivers installés
kubectl get csidrivers
kubectl get pods -n kube-system | grep csi
```

## Provisionnement statique (sans StorageClass)

Cas où l'administrateur crée le PV à la main (stockage existant, NFS, disque déjà présent) :

```yaml
apiVersion: v1
kind: PersistentVolume
metadata:
  name: nfs-donnees
spec:
  capacity:
    storage: 500Gi
  accessModes:
    - ReadWriteMany
  persistentVolumeReclaimPolicy: Retain
  storageClassName: ""              # vide : pas de provisionnement dynamique pour ce PV
  nfs:
    server: 10.0.0.5
    path: /exports/donnees
```

Le PVC correspondant déclare `storageClassName: ""` pour être lié à ce PV plutôt qu'à la classe par défaut. Piège classique : omettre cette ligne et voir un nouveau volume provisionné par la classe par défaut à la place du volume voulu.

## Pièges courants

- `storageClassName` omis dans un PVC : ce n'est pas "sans classe", c'est la classe par défaut. Pour du provisionnement statique, il faut écrire explicitement `storageClassName: ""`.
- Un paramètre de `parameters` erroné (type de disque inexistant, région incompatible) ne provoque pas d'erreur à l'application de la StorageClass : le PVC reste en `Pending` avec des événements explicites dans `kubectl describe pvc`.
- Les StorageClass sont des objets globaux : le nom `standard` signifie des choses différentes selon le fournisseur, ne pas présumer de sa sémantique.
- Changer les `parameters` d'une StorageClass existante ne modifie pas les PV déjà créés : ils restent avec leurs caractéristiques d'origine.
- Un PVC en `WaitForFirstConsumer` reste en `Pending` tant qu'aucun Pod ne le référence : ce n'est pas une erreur, vérifier que le Pod existe et est planifié.
- Un PVC lié à un PV dans une autre zone ne pourra jamais être monté : le Pod reste en `Pending` avec un événement d'incompatibilité de zone. Solution : `WaitForFirstConsumer` et topologie cohérente.
- `reclaimPolicy: Delete` sans `retention` applicative : une suppression de namespace (qui emporte ses PVC) détruit les données de façon irrévocable. Utiliser `Retain` en production.
- La réduction de taille d'un PVC est impossible : restaurer à partir d'une sauvegarde dans un nouveau PVC.

## Références

- https://kubernetes.io/docs/concepts/storage/storage-classes/
- https://kubernetes.io/docs/concepts/storage/dynamic-provisioning/
- https://kubernetes-csi.github.io/docs/
