```
podman build -t flask-test:v1 .
podman image list
podman run -p 5000:5000 flask-test:v1
podman ps
curl http://127.0.0.1:5000
```
