# Kind (Kubernetes IN Docker)

## Contexte

Kind exécute chaque node Kubernetes comme un conteneur Docker. Contrairement à minikube, il n'y a pas de machine virtuelle intermédiaire : le cluster démarre plus vite, se recrée en quelques secondes et se prête mieux à l'automatisation (CI, tests de manifests, test de règles RBAC). Choix de référence dans les tests end-to-end de Kubernetes lui-même.

## Kind vs Minikube

| Critère | Kind | Minikube |
|---|---|---|
| Modèle | Nodes = conteneurs Docker | VM ou conteneur Docker |
| Démarrage | Quelques secondes | Plus long |
| Multi-nodes | Simple, via fichier de config | Possible (`--nodes`) |
| Cas favori | CI, tests automatisés | Exploration interactive, add-ons intégrés |
| Cycle de vie | Créer/détruire sans état, prévu pour | Clusters persistants |

## Installation

```bash
# Prérequis : Docker (ou Podman, avec configuration spécifique)

# Linux x86-64
curl -Lo ./kind https://kind.sigs.k8s.io/dl/latest/kind-linux-amd64
chmod +x ./kind && sudo mv ./kind /usr/local/bin/kind

# macOS
brew install kind

# Vérifier
kind version
docker info   # Docker doit être fonctionnel
```

## Cycle de vie du cluster

```bash
# Créer un cluster (nom par défaut : kind)
kind create cluster

# Plusieurs clusters : le contexte kubeconfig suit automatiquement
kind create cluster --name dev
kind create cluster --name test
kubectl config get-contexts          # kind-dev, kind-test

# avec Podman
KIND_EXPERIMENTAL_PROVIDER=podman kind create cluster

# Choisir la version de Kubernetes via l'image du node
kind create cluster --image kindest/node\:v1.31.0

# Supprimer
kind delete cluster
kind delete cluster --name dev
kind delete clusters --all
```

## Cluster multi-nodes

La configuration des nodes passe par un fichier YAML :

```yaml
# kind-config.yaml
kind: Cluster
apiVersion: kind.x-k8s.io/v1alpha4
nodes:
  - role: control-plane
    extraPortMappings:       # exposer un port du node vers l'hôte
      - containerPort: 30080
        hostPort: 8080
        protocol: TCP
  - role: worker
  - role: worker
```

```bash
kind create cluster --config kind-config.yaml
kubectl get nodes -o wide
```

Options utiles du fichier de config : `kubeadmConfigPatches` (podSubnet, feature gates), `networking.apiServerPort`, `extraMounts` (monter un dossier de l'hôte dans un node).

## Charger des images

Le cluster ne voit pas les images de l'hôte. Deux méthodes :

```bash
# 1. Chargement direct (méthode de référence)
docker build -t mon-app:1.0.0 .
kind load docker-image mon-app:1.0.0
kind load docker-image mon-app:1.0.0 --name dev    # cluster précis

# 2. Construire directement dans les nodes du cluster
kind build node-image mon-app:1.0.0 .

# Vérifier depuis un node
kubectl run check --rm -it --image=mon-app:1.0.0 --restart=Never -- true
```

Avec `imagePullPolicy: IfNotPresent` et un tag local, le Pod utilise l'image chargée sans aller chercher un registre.

## Accéder aux applications

Kind n'a pas de tunnel équivalent à `minikube tunnel` : les choix sont le port-forward, les `extraPortMappings` ou l'ingress via NodePort.

```bash
# Méthode universelle
kubectl port-forward svc/web 8080:80

# Service en NodePort : l'IP est celle du node Docker
kubectl get nodes -o wide                 # colonne INTERNAL-IP
curl http://$(kubectl get nodes -o jsonpath='{.items[0].status.addresses[?(@.type=="InternalIP")].address}'):30080
```

### Ingress (NGINX)

```bash
# Le manifest officiel de kind configure l'ingress sur les ports 80/443 de l'hôte
kubectl apply -f https://raw.githubusercontent.com/kubernetes/ingress-nginx/main/deploy/static/provider/kind/deploy.yaml
kubectl wait --namespace ingress-nginx \
  --for=condition=ready pod --selector=app.kubernetes.io/component=controller \
  --timeout=120s

curl -H "Host: monapp.test" http://127.0.0.1
```

## Débogage

```bash
kind get clusters
kind get kubeconfig --name dev            # kubeconfig du cluster

# Entrer dans un node (c'est un conteneur)
docker exec -it kind-control-plane bash
crictl ps                                  # conteneurs vus par le runtime

# Logs de création (en cas d'échec de create)
kind export logs ./logs-incident
kind export logs ./logs-incident --name dev

# Régler un cluster à moitié mort : recréer est la méthode normale
kind delete cluster && kind create cluster
```

## Usage en CI

```bash
# GitHub Actions : action officielle
# - uses: helm/kind-action@v1
#   with:
#     cluster_name: test-cluster
#     node_image: kindest/node\:v1.31.0

# En ligne de commande, tester un chart Helm puis nettoyer
kind create cluster --name ci --wait 90s
helm upgrade --install web ./chart --wait --timeout 5m
kubectl apply -k overlays/test
kubectl get events --field-selector type=Warning
kind delete cluster --name ci
```

Le drapeau `--wait 90s` fait échouer la création si le cluster n'est pas prêt : indispensable en CI pour détecter un démarrage cassé.

## Pièges courants

- Les images doivent être rechargées après chaque `kind create cluster` : le `kind load docker-image` ne survit pas à une recréation. Scripter load après chaque create.
- `kind load` accepte les images présentes dans le démon Docker local ; avec Podman ou des registres mirror, vérifier que l'image existe bien avant le load.
- Un Service LoadBalancer reste en `EXTERNAL-IP: <pending>` : kind ne fournit pas de contrôleur LoadBalancer. Utiliser port-forward, extraPortMappings, ou installer MetalLB si nécessaire.
- Le port 80/443 de l'hôte utilisé par l'ingress kind entre en conflit avec tout service local déjà lié : vérifier avec `ss -tlnp` avant d'installer l'ingress.
- Les données disparaissent à la suppression du cluster, y compris les volumes : le mode kind suppose des manifests reproductibles, jamais d'état local précieux.
- Docker Desktop et kind : si Docker est redémarré, les clusters kind survivent mais l'IP du node peut changer ; refaire les entrées `/etc/hosts` liées aux ingress.
- Plusieurs clusters kind partagent le même réseau Docker : des noms de clusters différents évitent les collisions de contexte, mais le nombre total de nodes reste limité par les ressources de l'hôte.

## Références

- https://kind.sigs.k8s.io/docs/user/quick-start/
- https://kind.sigs.k8s.io/docs/user/configuration/
- https://kind.sigs.k8s.io/docs/user/ingress/
