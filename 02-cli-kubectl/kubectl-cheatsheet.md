# kubectl cheatsheet

## Contexte

Aide-mémoire des commandes kubectl les plus utilisées au quotidien, classées par tâche. Hypothèses : kubectl configuré sur un cluster accessible, notions de base des objets Kubernetes acquises (voir 01-fondamentaux).

## Configuration et contextes

```bash
# Voir la configuration en cours
kubectl config current-context
kubectl config get-contexts

# Changer de cluster / utilisateur / namespace
kubectl config use-context prod-cluster
kubectl config set-context --current --namespace=production

# Fusionner un kubeconfig
export KUBECONFIG=~/.kube/config:~/.kube/config2
kubectl config view --flatten > ~/.kube/merged && export KUBECONFIG=~/.kube/merged

# Vérifier qui on est et ce qu'on peut faire
kubectl auth whoami
kubectl auth can-i delete pods              # oui / non
kubectl auth can-i '*' '*' --as=system\:serviceaccount\:prod\:ci-bot
```

## Récupération d'informations

```bash
# Lister
kubectl get pods
kubectl get pods -A                         # tous les namespaces
kubectl get all -n production               # objets usuels d'un namespace
kubectl get pods -o wide                    # IP du Pod, node, image
kubectl get deploy,svc,ing                  # plusieurs types
kubectl get pods -l app=mon-app             # par label

# Détails et événements
kubectl describe pod mon-pod                # events en fin de sortie : première source de diagnostic
kubectl get events --sort-by=.metadata.creationTimestamp
kubectl get events --field-selector type=Warning

kubectl get --raw '/readyz?verbose'

# Vérifier l'état de convergence
kubectl get pods -w                         # watch en continu
kubectl get rs                              # ReplicaSets du Deployment
kubectl get deploy -o wide
```

## Format de sortie

```bash
kubectl get pods -o yaml
kubectl get pods -o json
kubectl get pods -o custom-columns='NAME:.metadata.name,NODE:.spec.nodeName,IP:.status.podIP'

# jsonpath : extraction ciblée
kubectl get pods -o jsonpath='{.items[*].metadata.name}'
kubectl get nodes -o jsonpath='{range .items[*]}{.metadata.name}{"\t"}{.status.nodeInfo.kubeletVersion}{"\n"}{end}'

# Colonne STATUS tronquée par get pods : la version complète
kubectl get pods -o jsonpath='{range .items[*]}{.metadata.name}{"\t"}{.status.phase}{"\n"}{end}'
```

## Création et modification

```bash
# Appliquer des manifests (méthode de référence)
kubectl apply -f deployment.yaml
kubectl apply -R -f ./manifests/
kubectl apply --dry-run=server -f folder/ -R --prune
kubectl diff -f deployment.yaml             # prévisualiser les changements

# Générer un squelette sans créer
kubectl create deployment web --image=nginx:1.27 --dry-run=client -o yaml > deploy.yaml
kubectl create job pi --image=perl --dry-run=client -o yaml
kubectl expose deployment web --port=80 --type=ClusterIP --dry-run=client -o yaml
kubectl run debug --image=busybox -it --rm --restart=Never -- sh

# Édition en place (à éviter en production, pas de traçabilité)
kubectl edit deployment web

# Patch ciblé
kubectl patch deployment web -p '{"spec":{"replicas":5}}'
kubectl scale deployment web --replicas=5

# Étiqueter et annoter
kubectl label pods mon-pod env=prod --overwrite
kubectl annotate deployment web kubernetes.io/change-cause="v1.2.3 : fix timeout"
```

## Débogage des Pods

```bash
# Logs
kubectl logs mon-pod
kubectl logs -f mon-pod                     # suivre en continu
kubectl logs mon-pod -c mon-conteneur       # conteneur précis
kubectl logs mon-pod --previous             # logs du conteneur qui vient de crasher
kubectl logs deploy/web --all-pods --prefix # logs de tous les pods du Deployment

# Exécuter des commandes dans un conteneur
kubectl exec -it mon-pod -- sh
kubectl exec mon-pod -- cat /etc/hostname
kubectl debug -it mon-pod --image=busybox --target=mon-conteneur   # conteneur éphémère de debug

# Copier des fichiers
kubectl cp mon-pod:/var/log/app.log ./app.log
kubectl cp ./config.json mon-pod:/tmp/config.json

# Ouvrir un service localement
kubectl port-forward svc/web 8080:80
kubectl port-forward pod/mon-pod 5432:5432
```

## Débogage réseau depuis le cluster

```bash
# Pod de diagnostic jetable avec shell et outils réseau
kubectl run netcheck --rm -it --image=nicolaka/netshoot --restart=Never -- bash

kubectl run tmp-net-test -n default --image=curlimages/curl --rm -it --restart=Never --rm -- curl -v --max-time 10 http://production-publish-loadbalancer.production-publish-namespace.svc.cluster.local/

# Ou un shell interactif pour plusieurs tests :
kubectl run tmp-net-test -n default --image=busybox:1.36 --rm -it --restart=Never -- sh
# Résolution DNS
nslookup production-publish-loadbalancer.production-publish-namespace.svc.cluster.local
# Test HTTP via le FQDN
wget -O- -T 10 http://production-publish-loadbalancer.production-publish-namespace.svc.cluster.local/
# Test direct via le ClusterIP (même chose, contournement DNS)
wget -O- -T 10 http://10.3.74.78/
```

## Rollouts et déploiements

```bash
kubectl rollout status deployment/web
kubectl rollout history deployment/web
kubectl rollout restart deployment/web      # redeploiement propre (rotation des Pods)
kubectl rollout undo deployment/web         # retour à la révision précédente
kubectl rollout undo deployment/web --to-revision=2
kubectl set image deployment/web web=nginx:1.28
```

## Nodes

```bash
kubectl get nodes -o wide
kubectl describe node node-1
kubectl top node                            # consommation (nécessite metrics-server)
kubectl cordon node-1                       # interdire de nouveaux Pods
kubectl drain node-1 --ignore-daemonsets --delete-emptydir-data
kubectl uncordon node-1

# Vérifier les taints et l'affinité d'un node
kubectl get node node-1 -o jsonpath='{.spec.taints}'
```

## Consommation de ressources

```bash
kubectl top pods
kubectl top pods --containers
kubectl top pods -A --sort-by=memory
kubectl top nodes
```

## RBAC

```bash
kubectl get sa -A                           # ServiceAccounts
kubectl get roles,rolebindings -n production
kubectl get clusterroles,clusterrolebindings
kubectl auth can-i create deployments -n production
kubectl auth can-i list secrets --as=system\:serviceaccount\:prod\:deployer
```

## Nettoyage

```bash
kubectl delete -f deployment.yaml
kubectl delete pod mon-pod                  # pod au status Failed/CrashLoopBackOff
kubectl delete pods -l app=mon-app --now
kubectl delete deploy,svc,ing -l app=mon-app
kubectl delete ns production --wait=false   # suppression asynchrone (les objets internes suivent)
```

## Secrets et ConfigMaps

```bash
kubectl create secret generic db-pass --from-literal=password='s3cr3t'
kubectl create secret generic db-pass --from-file=./password.txt
kubectl create configmap app-conf --from-file=./app.conf
kubectl get secret db-pass -o jsonpath='{.data.password}' | base64 -d
kubectl get configmap app-conf -o yaml
```

## Alias et raccourcis recommandés

```bash
# À ajouter dans ~/.bashrc ou ~/.zshrc
alias k=kubectl
alias kgp='kubectl get pods'
alias kgs='kubectl get svc'
alias kgd='kubectl get deploy'
alias kl='kubectl logs -f'
alias kex='kubectl exec -it'
alias kaf='kubectl apply -f'

# Autocomplétion (bash)
source <(kubectl completion bash)
alias k=kubectl && complete -o default -F __start_kubectl k

# kubectx et kubens (hors kubectl, très utiles en multi-cluster)
# kubectx : change de contexte ; kubens : change de namespace courant
```

## Réflexes de diagnostic

1. `kubectl get pods` : le Pod existe-t-il, quel statut.
2. `kubectl describe pod <p>` : bloc Events en bas, cause immédiate.
3. `kubectl logs <p> --previous` : pourquoi le conteneur précédent est mort.
4. `kubectl get events --sort-by=.metadata.creationTimestamp` : chronologie du namespace.
5. `kubectl get rs` : le ReplicaSet a-t-il bien créé les réplicas attendus.

## Références

- https://kubernetes.io/docs/reference/kubectl/cheatsheet/
- https://kubernetes.io/docs/reference/kubectl/jsonpath/
