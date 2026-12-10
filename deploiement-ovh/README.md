# Déploiement Kubernetes sur OVH Public Cloud

## Liens

- https://www.ovhcloud.com/fr/public-cloud/kubernetes/
- https://docs.ovhcloud.com/fr/guides/public-cloud/containers-orchestration/managed-kubernetes/create-cluster
- https://docs.ovhcloud.com/fr/guides/manage-and-operate/api/first-steps
- https://registry.terraform.io/providers/ovh/ovh/latest/docs

## Déploiement cluster

Sur OVHcloud Managed Kubernetes, le plan de contrôle (control plane) est entièrement géré par OVH et est gratuit. On ne déclares donc pas de nœud maître dans le code, uniquement le cluster lui-même (qui inclut le control plane) et le groupe de nœuds (node pool) contenant les workers.

### Déploiement étape par étape

1. **Préparer les identifiants API OVH:**
Génère les clés d'API sur la page `[https://api.ovh.com/createToken/](https://api.ovh.com/createToken/)` en autorisant les droits `GET`, `POST`, `PUT` et `DELETE` sur `/cloud/project/*`. Exporte-les ensuite dans le terminal:

```bash
export OVH_ENDPOINT="ovh-eu"
export OVH_APPLICATION_KEY="ovh_app_key"
export OVH_APPLICATION_SECRET="ovh_app_secret"
export OVH_CONSUMER_KEY="ovh_consumer_key"
```

Les variables d'environnements peuvent être placées dans un fichier `.env` pour être chargées avant exécution avec `set -a && source .env && set +a`.

Ou dans le terraform.tfvars, lié à des variables:

```hcl
provider_application_key    = "ovh_app_key"
provider_application_secret = "ovh_app_secret"
provider_consumer_key       = "ovh_consumer_key"
```

2. **Initialiser et appliquer la configuration:**
Pour isoler `service_name` (et d'autres paramètres sensibles ou propres à l'environnement) dans un fichier `.tfvars`, crée un fichier `terraform.tfvars` à la racine du projet et passe-le à `terraform apply`.

Ajoute ce fichier dans le même dossier que les fichiers `.tf`:

```hcl
service_name = "ID_DU_PROJET_CLOUD"
region       = "GRA7"
cluster_name = "mon-cluster-k8s"
node_flavor  = "b2-7"
```

Lance les commandes suivantes dans le dossier contenant les fichiers `.tf`:

```bash
terraform init
terraform validate
terraform plan
terraform apply
```

* **Si un fichier est nommé autrement (ex: `ovh-dev.tfvars`):** précise-le explicitement avec `-var-file`:

```bash
terraform apply -var-file="ovh-dev.tfvars"
```

*(Valide en tapant `yes` lorsque Terraform le demande. La création prend environ 5 à 10 minutes).*

3. **Se connecter au cluster:**
Une fois le déploiement terminé, extrais le fichier `kubeconfig` généré par Terraform et teste la connexion:

```bash
terraform output -raw kubeconfig > kubeconfig.yaml
export KUBECONFIG=$(pwd)/kubeconfig.yaml
kubectl get nodes
```

4. **Destruction du cluster**

```bash
terraform destroy
```

