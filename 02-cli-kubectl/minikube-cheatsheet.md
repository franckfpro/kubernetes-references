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
