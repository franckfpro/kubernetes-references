# Minikube

## Cheats

```bash
# demarrage
minikube config set rootless true
minikube config set driver podman
minikube start

# verification
kubectl get nodes -o wide
minikube profile list
minikube status

# ajout worker
minikube node add
# erreur de cpuset dans cgroup.controllers debian 13

# debug
minikube status --node=minikube-m02
minikube logs --node=minikube-m02 --last-start-only
podman ps -a

# images
## build
minikube image build -t flask-test:v1 .
## ou copy
minikube image load flask-test:v1
minikube image ls

# deploiment
kubectl create deployment flask --image=flask-test:v1
kubectl expose deployment flask --type=NodePort --port=5000
minikube service flask --url

# dashboard
minikube addons list
minikube addons enable metrics-server
kubectl top nodes
minikube dashboard

# fin
minikube delete
```

## Contexte

Minikube fait tourner un cluster Kubernetes local, destiné au développement et à l'apprentissage. Il crée une machine virtuelle, un conteneur Docker ou un processus nu (driver none) qui héberge un control plane et, optionnellement, des nodes supplémentaires. Ce n'est pas un outil de production : c'est le bac à sable de référence pour tester des manifests, des charts Helm et des add-ons.

## Installation

```bash
# Linux (x86-64)
curl -LO https://storage.googleapis.com/minikube/releases/latest/minikube-linux-amd64
sudo install minikube-linux-amd64 /usr/local/bin/minikube && rm minikube-linux-amd64

# macOS
brew install minikube

# Vérifier les prérequis du système
minikube start --dry-run
```

Un driver de virtualisation doit être disponible : Docker, Podman, KVM2 (Linux), Hyper-V (Windows), qemu ou virtualbox. Le driver Docker est le plus simple si Docker Desktop ou Docker Engine est déjà installé.

Pour Podman:

```bash
minikube config set rootless true
minikube start --driver=podman --dry-run
```

## Cycle de vie du cluster

```bash
# Démarrer avec des ressources maîtrisées
minikube start --cpus=4 --memory=6g --disk-size=40g

# Choisir la version de Kubernetes
minikube start --kubernetes-version=v1.31.0

# Cluster multi-nodes (simulation de scheduling et d'incidents)
minikube start --nodes=3
# Ajouter un worker à un cluster existant
minikube node add -p multinode
# Supprimer un worker
minikube node delete m03 -p multinode

# Profils : plusieurs clusters indépendants
minikube start -p dev-cluster
minikube profile list
minikube profile dev-cluster

# État et arrêt
minikube status
minikube stop          # conserve l'état du cluster
minikube pause         # gèle les Pods (plus rapide à reprendre)
minikube unpause
minikube delete        # détruit tout
minikube delete --all --purge   # y compris la configuration
```

## Accès et contexte

```bash
# Minikube met à jour automatiquement ~/.kube/config
kubectl config current-context      # "minikube" ou le nom du profil

# Utiliser kubectl embarqué (identique au kubectl externe)
minikube kubectl -- get pods -A

# Dashboard et opens
minikube dashboard
minikube addons enable metrics-server
```

## Accéder aux applications

### Le piège du Service type LoadBalancer

Minikube tourne dans une VM : l'IP externe du Service LoadBalancer n'est pas joignable directement depuis l'hôte. Le tunnel règle cela.

```bash
# Terminal dédié, à laisser tourner
minikube tunnel

# Dans un autre terminal : le champ EXTERNAL-IP passe de <pending> à 127.0.0.1
kubectl get svc
curl http://127.0.0.1:8080
```

### Les autres méthodes

```bash
minikube service web --url                 # URL joignable depuis l'hôte
kubectl port-forward svc/web 8080:80       # méthode universelle, fonctionne partout
minikube service list
```

### Ingress

```bash
minikube addons enable ingress
kubectl get ingress -A                     # l'IP correspond à celle de la VM minikube

# Ajouter un hostname local (à répéter si l'IP de la VM change)
echo "$(minikube ip) monapp.test" | sudo tee -a /etc/hosts
curl http://monapp.test
```

## Add-ons utiles

```bash
minikube addons list
minikube addons enable ingress             # contrôleur ingress + admission webhook
minikube addons enable metrics-server      # nécessaire à kubectl top
minikube addons enable dashboard
minikube addons enable registry            # registre d'images local
minikube addons enable registry-creds
minikube addons enable storage-provisioner-gluster   # à la demande uniquement
minikube addons disable ingress
```

## Images : construire et charger

Les images construites sur l'hôte ne sont pas visibles du cluster tant qu'elles ne sont pas chargées dans le daemon de la VM.

```bash
# Chargement direct depuis le cache Docker local (driver Docker)
minikube image load mon-app:1.0.0
minikube image ls
minikube image rm mon-app:1.0.0

# Construire côté cluster
eval $(minikube docker-env)                # pointe le client Docker vers la VM
docker build -t mon-app:1.0.0 .
# avec imagePullPolicy: IfNotPresent, le Pod utilise l'image locale
eval $(minikube docker-env -u)             # revenir au Docker de l'hôte
```

Avec `docker-env`, attention : toutes les commandes docker du shell courant ciblent la VM minikube, pas l'hôte.

## Volumes et montage

```bash
# PVC : provisionnés par le provisioner interne, stockés dans la VM
kubectl get pv

# Monter un dossier de l'hôte dans la VM
minikube mount /home/user/data:/mnt/host-data
# puis hostPath: /mnt/host-data dans les manifests

# Copier un fichier vers un node
minikube cp /home/user/app.tar.gz /tmp/app.tar.gz
```

## Débogage

```bash
minikube logs                              # logs des composants internes
minikube logs -f
minikube ssh                               # entrer dans la VM
minikube node list
minikube node add                          # ajouter un node à chaud
minikube node delete node-3
minikube update-context                    # resynchroniser le kubeconfig
minikube ip                                # IP de la VM (pour /etc/hosts)
```

## Réinitialisation rapide

```bash
# Cluster cassé, manifests sains : reconstruire proprement
minikube delete -p minikube
minikube start --cpus=4 --memory=6g
kubectl get nodes
```

## Pièges courants

- `ImagePullBackOff` sur une image locale : l'image n'existe pas dans le runtime de la VM. Passer par `minikube image load` ou `docker-env`, ou taguer l'image avec le registre local du add-on registry.
- Le champ `EXTERNAL-IP: <pending>` d'un LoadBalancer n'est pas une erreur : c'est l'absence du tunnel. Lancer `minikube tunnel` dans un terminal permanent.
- L'IP de la VM change après un `minikube delete` puis `start` : les entrées `/etc/hosts` liées aux ingress deviennent obsolètes, les rafraîchir avec `minikube ip`.
- Ressources par défaut trop basses pour Helm et les opérateurs : allouer au minimum 4 CPUs et 6 Go dès le `start`, sinon ajouter un node ou recréer le cluster avec `--cpus/--memory`.
- Les données des PVC sont perdues au `minikube delete` : sauvegarder avant de recréer le cluster.
- `kubectl` externe et `minikube kubectl --` peuvent avoir des versions différentes : en cas d'erreur de schema, aligner les versions ou utiliser systématiquement l'une des deux.

## Références

- https://minikube.sigs.k8s.io/docs/start/
- https://minikube.sigs.k8s.io/docs/handbook/addons/
- https://minikube.sigs.k8s.io/docs/handbook/accessing/
- [minikube-installation-guide.md - kata-containers](https://github.com/kata-containers/documentation/blob/master/install/minikube-installation-guide.md)
- [Installing Kubernetes Cluster using Minikube](https://www.codingshuttle.com/kubernetes-handbook/installing-kubernetes-cluster-using-minikube)
- https://www.stephane-robert.info/docs/conteneurs/orchestrateurs/minikube/
