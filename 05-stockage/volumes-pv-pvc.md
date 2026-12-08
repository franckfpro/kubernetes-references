# Volumes, PV et PVC

## Contexte

Les conteneurs sont éphémères : leur filesystem est détruit à chaque recréation. Les volumes Kubernetes dissocient les données du cycle de vie des conteneurs, et la séparation PV/PVC dissocie le stockage (infra) de la demande de stockage (app). Cette fiche couvre la mécanique de liaison et les volumes spéciaux (emptyDir, hostPath, projections).

## Les trois niveaux

```text
Pod ──► volume (référence nommée dans spec.volumes)
          │
          ▼
      PersistentVolumeClaim (demande, créé par l'équipe app)
          │
          ▼
      PersistentVolume (ressource réelle, créée par admin ou provisionneur dynamique)
```

Règle centrale : le PVC est l'objet utilisateur. Un Pod ne demande jamais un PV directement, il référence un PVC. La liaison est en one-to-one : un PVC est lié à exactement un PV.

## Volume éphémère : emptyDir

Vide à la création du Pod, supprimé avec lui. Deux usages : cache temporaire et espace de travail partagé entre conteneurs d'un même Pod.

```yaml
spec:
  containers:
    - name: app
      volumeMounts:
        - name: cache
          mountPath: /var/cache
    - name: sidecar
      volumeMounts:
        - name: cache
          mountPath: /shared
  volumes:
    - name: cache
      emptyDir:
        medium: Memory      # en RAM (tmpfs), compte dans la mémoire du conteneur
        # sizeLimit: 1Gi    # optionnel, sinon limité par la mémoire du Pod si medium: Memory
```

Piège : `medium: Memory` sans `sizeLimit` peut consommer toute la mémoire du node.

## Volumes projetés

### secret et configMap

Injectent des fichiers dans le Pod, mis à jour automatiquement (après un délai de propagation) quand la source change, sauf si le Pod utilise des sous-chemins avec `subPath`.

```yaml
  volumes:
    - name: app-config
      configMap:
        name: app-config
    - name: tls-certs
      secret:
        secretName: monapp-tls
  containers:
    - name: web
      volumeMounts:
        - name: app-config
          mountPath: /etc/app
          readOnly: true
        - name: tls-certs
          mountPath: /etc/tls
          readOnly: true
```

### projected (downwardAPI, serviceAccountToken)

```yaml
  volumes:
    - name: kube-api-access
      projected:
        sources:
          - serviceAccountToken:
              path: token
              expirationSeconds: 3600
          - downwardAPI:
              items:
                - path: labels
                  fieldRef:
                    fieldPath: metadata.labels
          - configMap:
              name: app-config
              items:
                - key: config.yaml
                  path: config.yaml
```

## La liaison PVC / PV

```yaml
# PVC
apiVersion: v1
kind: PersistentVolumeClaim
metadata:
  name: mon-app-data
  namespace: production
spec:
  accessModes:
    - ReadWriteOnce
  storageClassName: fast-ssd
  resources:
    requests:
      storage: 50Gi
```

Liaison réussie si un PV est disponible avec : capacité >= demande, accessModes compatibles, storageClassName identique (ou les deux vides en provisionnement statique). La liaison est une inscription dans le PV : le PVC devient `Bound` et garde ce PV tant qu'il existe.

### AccessModes

| Mode | Sémantique | Usage |
|---|---|---|
| RWO (ReadWriteOnce) | Monté en lecture-écriture par un seul node | Bases de données, la plupart des apps |
| ROX (ReadOnlyMany) | Lecture par plusieurs nodes | Configs partagées |
| RWX (ReadWriteMany) | Lecture-écriture par plusieurs nodes | NFS, CephFS, stockage partagé |
| RWOP (ReadWriteOncePod) | Un seul Pod (nouveau, peu répandu) | Cas très spécifiques |

L'accessMode est une capacité déclarée, pas une garantie au niveau fichier : RWX sur du block storage n'est pas possible, RWO signifie "un node", pas "un Pod".

## Utilisation dans un Pod

```yaml
spec:
  containers:
    - name: app
      volumeMounts:
        - name: data
          mountPath: /var/lib/app
          subPath: mon-app        # isole un sous-dossier du volume
          readOnly: false
  volumes:
    - name: data
      persistentVolumeClaim:
        claimName: mon-app-data
        readOnly: false
```

## Cycle de vie

- Création : PVC `Pending` tant que pas de PV compatible (ou provisionnement dynamique en attente).
- Liaison : PVC `Bound`, le PV passe de `Available` à `Bound`.
- Suppression du Pod : le PVC et le PV survivent.
- Suppression du PVC : selon la reclaimPolicy du PV (Delete ou Retain). Un PV `Released` attend une décision manuelle.
- Un PVC en cours d'usage (Pod monté) est protégé par `pvc-protection` : il reste en `Terminating` jusqu'à ce que le dernier Pod le libère.

```bash
# Voir qui utilise un PVC
kubectl get pvc mon-app-data -n production
kubectl describe pv pvc-abc123        # Claim, Used By

# Vérifier la chaîne complète
kubectl get pvc,pv -o wide
```

## Commandes utiles

```bash
kubectl get pvc -A
kubectl get pv
kubectl describe pvc mon-app-data -n production
kubectl get pv pvc-abc123 -o jsonpath='{.spec.claimRef.name}{"\t"}{.status.phase}'

# Voir la consommation réelle d'un volume (depuis le Pod)
kubectl exec mon-app -- df -h /var/lib/app

# Copier des données dans un volume (Pod temporaire avec le même PVC)
kubectl run data-move --rm -it --image=busybox:1.36 --restart=Never \
  --overrides='{
    "spec": {
      "containers": [{
        "name": "dm",
        "image": "busybox:1.36",
        "command": ["sh"],
        "stdin": true, "tty": true,
        "volumeMounts": [{"name":"data","mountPath":"/data"}]
      }],
      "volumes": [{
        "name":"data",
        "persistentVolumeClaim":{"claimName":"mon-app-data"}
      }]
    }
  }'
```

## Redimensionnement

```bash
kubectl patch pvc mon-app-data -n production -p '{"spec":{"resources":{"requests":{"storage":"100Gi"}}}}'
kubectl describe pvc mon-app-data   # événements Resizing
```

Conditions : `allowVolumeExpansion: true` sur la StorageClass, augmentation uniquement. Voir la fiche storage-classes.md.

## Pièges courants

- `subPath` fige la configuration : un ConfigMap monté avec `subPath` n'est plus mis à jour automatiquement dans le Pod. À réserver aux données, pas aux configs.
- Un Pod en `ContainerCreating` bloqué sur "FailedAttachVolume" : le volume est attaché à un autre node (Pod fantôme sur un node mort). Attacher/détacher est asynchrone selon le fournisseur.
- `ReadOnlyMany` n'est pas "plus rapide" : certains fournisseurs le facturent ou le limitent. Ne pas confondre accessMode et performance.
- Un PVC dans un namespace, un PV dans aucun : on ne peut pas déplacer un PVC d'un namespace à l'autre. Planifier les volumes par namespace dès le départ.
- emptyDir et les `terminationGracePeriodSeconds` longs : les données disparaissent à la fin de la terminaison, pas avant. Pour de la persistance réelle, un PVC est obligatoire.
- Montage d'un Secret avec `defaultMode` omis : les fichiers sont en 0644 par défaut (droits potentiellement trop permissifs). Fixer explicitement `defaultMode: 0400`.
- RWX exige un backend qui le supporte (NFS, CephFS, EFS, Azure Files) : vouloir du RWX sur du block storage (EBS, PD) échoue à la création.
- ConfigMap monté et modifié : les fichiers sont mis à jour après un délai (typiquement une minute via kubelet), mais un conteneur qui lit la config au démarrage ne la recharge pas de lui-même. Un restart ou un mécanisme applicatif de rechargement est nécessaire.

## Références

- https://kubernetes.io/docs/concepts/storage/persistent-volumes/
- https://kubernetes.io/docs/concepts/storage/volumes/
- https://kubernetes.io/docs/tasks/configure-pod-container/configure-persistent-volume-storage/
