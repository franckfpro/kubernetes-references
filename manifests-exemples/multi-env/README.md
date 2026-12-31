```
# Deploiement par environnement
kubectl apply -k overlays/dev
kubectl apply -k overlays/rec
kubectl apply -k overlays/prod

# Verification (exemple en dev)
kubectl get pods -n publish-namespace-dev -l app=publish
kubectl get deploy -n publish-namespace-dev -l app=publish
kubectl get services -n publish-namespace-dev -l app=publish
kubectl get svc dev-publish-loadbalancer -n publish-namespace-dev -o jsonpath='{.status.loadBalancer.ingress[].ip}'

# Verification de la valeur de ENV dans le ConfigMap
kubectl get configmap publish-config -n publish-namespace-dev -o jsonpath='{.data.ENV}'

# Verification de la variable injectee dans le pod
kubectl get deploy publish-deployment -n publish-namespace-dev \
  -o jsonpath='{.spec.template.spec.containers[0].env[?(@.name=="ENV")].valueFrom.configMapKeyRef.name}'

# Apercu du rendu sans appliquer
kubectl kustomize overlays/prod
```
