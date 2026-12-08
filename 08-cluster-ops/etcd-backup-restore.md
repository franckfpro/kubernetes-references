# Sauvegarde et restauration etcd

## Contexte

etcd est la seule source de vérité du cluster : tous les objets (Deployments, Secrets, ConfigMaps, CRD) y sont stockés. Une sauvegarde d'etcd est la seule garantie de restaurer un cluster détruit. Sans elle, une perte du control plane signifie reconstruire l'état à la main à partir des manifests Git, des notes et de la mémoire.

## Ce que couvre et ne couvre pas une sauvegarde etcd

| Couvert | Non couvert |
|---|---|
| Tous les objets Kubernetes (Pods, Secrets, CRD...) | Les données applicatives des volumes (PVC) |
| Configuration RBAC, ServiceAccounts | Les certificates et PKI du cluster |
| Le contenu des ConfigMaps et Secrets | Les images (dans les registres) |
| L'état des Nodes tels que mémorisé | Les clusters managés (control plane chez le fournisseur) |

Une stratégie complète associe : sauvegarde etcd (l'état du cluster), sauvegarde des données (velero pour les volumes et les ressources, plus rapide à restaurer que le rayon etcd), et manifests versionnés dans Git (le retour à un état voulu, pas à l'état du jour J).

## Sauvegarde manuelle

```bash
# Sur un node control-plane, avec les certificats du cluster (kubeadm)
ETCDCTL_API=3 etcdctl snapshot save /backup/etcd-snapshot-$(date +%Y%m%d-%H%M).db \
  --endpoints=https://127.0.0.1:2379 \
  --cacert=/etc/kubernetes/pki/etcd/ca.crt \
  --cert=/etc/kubernetes/pki/etcd/server.crt \
  --key=/etc/kubernetes/pki/etcd/server.key

# Vérifier l'intégrité et la taille
ETCDCTL_API=3 etcdctl snapshot status /backup/etcd-snapshot-*.db --write-table
```

Le snapshot contient l'état logique au moment T, y compris les données des objets secrets (chiffrées ou non selon la configuration de l'EncryptionConfiguration).

## Sauvegarde automatisée

Le pattern recommandé : un CronJob sur le control plane (avec hostPath vers la PKI) ou un timer systemd, avec export vers un stockage externe.

```yaml
apiVersion: batch/v1
kind: CronJob
metadata:
  name: etcd-backup
  namespace: kube-system
spec:
  schedule: "0 2 * * *"
  timeZone: "Europe/Paris"
  concurrencyPolicy: Forbid
  jobTemplate:
    spec:
      template:
        spec:
          nodeSelector:
            node-role.kubernetes.io/control-plane: ""
          hostNetwork: true
          tolerations:
            - key: node-role.kubernetes.io/control-plane
              operator: Exists
          containers:
            - name: etcd-backup
              image: registry.k8s.io/etcd:3.5.15-0
              command:
                - sh
                - -c
                - |
                  ETCDCTL_API=3 etcdctl snapshot save /backup/etcd-snap.db \
                    --endpoints=https://127.0.0.1:2379 \
                    --cacert=/etc/kubernetes/pki/etcd/ca.crt \
                    --cert=/etc/kubernetes/pki/etcd/server.crt \
                    --key=/etc/kubernetes/pki/etcd/server.key \
                  && etcdctl snapshot status /backup/etcd-snap.db
              volumeMounts:
                - name: etcd-pki
                  mountPath: /etc/kubernetes/pki/etcd
                  readOnly: true
                - name: backup
                  mountPath: /backup
          restartPolicy: OnFailure
          volumes:
            - name: etcd-pki
              hostPath:
                path: /etc/kubernetes/pki/etcd
                type: Directory
            - name: backup
              hostPath:
                path: /var/backups/etcd
                type: DirectoryOrCreate
```

Compléments indispensables à ce CronJob : export du snapshot hors du node (rclone, velero, s3cmd), rotation locale, et vérification périodique de restaurabilité. Une sauvegarde jamais restaurée en test n'est pas une sauvegarde.

## Outils dédiés

| Outil | Rôle |
|---|---|
| etcd-backup via CronJob | Simple, natif, à base de kubeadm |
| Velero | Sauvegarde et restauration des ressources ET des volumes, par namespace, planifiée |
| etcd-defrag / etcdctl | Maintenance (compaction, defrag) plutôt que sauvegarde |
| k8s-snapshots / trilio | Alternatives orientées stockage |

Velero complète etcd : il permet de restaurer un namespace précis sans restaurer le cluster entier.

```bash
# Velero : sauvegarde du namespace production avec volumes
velero backup create prod-daily --include-namespaces production --default-volumes-to-fsbackup
velero restore create --from-backup prod-daily
```

## Restauration

La restauration d'etcd est une opération destructive : elle remplace l'état courant par l'état du snapshot. Elle se fait sur un control plane arrêté.

```bash
# 1. Arrêter etcd (selon l'installation : static pod, systemd)
# kubeadm : les static pods sont gérés par kubelet, arrêter via le manifest
mv /etc/kubernetes/manifests/etcd.yaml /tmp/

# 2. Restaurer le snapshot dans un dossier propre
ETCDCTL_API=3 etcdctl snapshot restore /backup/etcd-snap.db \
  --data-dir=/var/lib/etcd-restored \
  --name=<nom-du-node-etcd> \
  --initial-cluster=<nom-du-node>=https://<ip>:2380 \
  --initial-advertise-peer-urls=https://<ip>:2380

# 3. Remplacer le dossier de données
mv /var/lib/etcd /var/lib/etcd.broken
mv /var/lib/etcd-restored /var/lib/etcd

# 4. Redémarrer etcd
mv /tmp/etcd.yaml /etc/kubernetes/manifests/

# 5. Vérifier la santé et l'état des objets
kubectl get nodes
kubectl get pods -A
```

En cluster multi-membres etcd, la restauration se fait depuis le snapshot d'un membre et les autres membres rejoignent le cluster restauré ; la procédure dépend de l'installation (kubeadm : reconstruire les control planes un par un).

## Clusters managés

EKS, GKE, AKS : pas d'accès à etcd, le fournisseur gère la disponibilité mais pas la restauration de vos objets. La sauvegarde pertinente devient :

- Velero ou équivalent pour les ressources et les volumes.
- Manifests Git (ArgoCD/Flux) pour l'infrastructure déclarative.
- Sauvegardes des bases de données applicatives, hors Kubernetes si besoin.

## Vérifier la chaîne de sauvegarde

```bash
# Présence et fraîcheur des snapshots
ls -lh /var/backups/etcd/
stat /var/backups/etcd/etcd-snap.db | grep Modify

# Vérifier un snapshot
ETCDCTL_API=3 etcdctl snapshot status /var/backups/etcd/etcd-snap.db --write-table

# Vérifier la santé etcd courante
kubectl get pods -n kube-system | grep etcd
kubectl exec -n kube-system etcd-<node> -- etcdctl \
  --cacert /etc/kubernetes/pki/etcd/ca.crt \
  --cert /etc/kubernetes/pki/etcd/healthcheck-client.crt \
  --key /etc/kubernetes/pki/etcd/healthcheck-client.key \
  endpoint health
```

## Pièges courants

- Sauvegarder sans exporter hors du node : la perte du node (disque) emporte la sauvegarde. L'export externe fait partie de la sauvegarde, pas de l'optionnel.
- Sauvegarde restaurable uniquement avec les certificats de l'époque : archiver la PKI (`/etc/kubernetes/pki`) avec le snapshot, ou la recréer lors de la restauration.
- Un snapshot restauré sur un cluster dont les nodes ont changé (adresses IP, noms) : la restauration exige les paramètres `--initial-cluster` cohérents, à documenter à l'avance.
- Négliger la restauration des données (PVC) : etcd restauré, les volumes restent vides ou décalés. Velero ou les sauvegardes applicatives complètent obligatoirement.
- Rotation infinie : les snapshots remplissent le disque du node, qui passe en DiskPressure et fait tomber le control plane. Limiter le nombre de snapshots conservés.
- Sauvegarde de tous les jours sans test de restauration : le jour J, la PKI manquante ou la version d'etcd incompatible fait échouer l'opération. Programmer un exercice trimestriel sur un cluster éphémère.
- Modifier l'EncryptionConfiguration sans plan de migration : les secrets chiffrés avec l'ancienne clé deviennent illisibles après restauration si la clé a disparu. Conserver les clés de chiffrement avec les sauvegardes.
- Clusters managés : chercher à "sauvegarder etcd" est impossible et inutile ; le vrai chantier est la reproductibilité de l'état (GitOps) et les données.

## Références

- https://kubernetes.io/docs/tasks/administer-cluster/configure-upgrade-etcd/
- https://etcd.io/docs/v3.5/op-guide/recovery/
- https://velero.io/docs/
