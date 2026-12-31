```
# Deploiement par environnement
kubectl apply -k overlays/dev
kubectl apply -k overlays/rec
kubectl apply -k overlays/prod

# Verification (exemple en dev)
kubectl get pods -n hello-app-dev -l app=hello-world
kubectl get deploy -n hello-app-dev -l app=hello-world
kubectl get services -n hello-app-dev -l app=hello-world
kubectl get svc hello-world -n hello-app-dev -o jsonpath='{.status.loadBalancer.ingress[].ip}'

# Verification de la valeur de ENV dans le ConfigMap
kubectl get configmap hello-world-config -n hello-app-dev -o jsonpath='{.data.ENV}'

# Verification de la variable injectee dans le pod
kubectl get deploy hello-world-deployment -n hello-app-dev \
  -o jsonpath='{.spec.template.spec.containers[0].env[?(@.name=="ENV")].valueFrom.configMapKeyRef.name}'

# Apercu du rendu sans appliquer
kubectl kustomize overlays/prod
```
