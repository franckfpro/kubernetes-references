# K3s

**K3s** est une distribution Kubernetes légère et certifiée CNCF (binaire d'environ 70 Mo, référencée dans le guide en version `v1.36.2+k3s1` avec Kubernetes `v1.36`) conçue pour l'edge computing, l'IoT, les homelabs et la production légère. Elle regroupe tous les composants d'un cluster dans un unique exécutable (`/usr/local/bin/k3s`) géré via un service système (`systemd` ou OpenRC), avec un démarrage rapide et des besoins matériels réduits (à partir de 2 cœurs / 2 Go RAM / 10 Go SSD pour un `server`, et 1 cœur / 512 Mo RAM / 5 Go pour un `agent`).

---

### Architecture et composants intégrés

* **Nœuds `server` et `agent` :**
* `server` (control plane) : héberge l'API server, le scheduler, le controller-manager et le datastore, et peut également exécuter des pods applicatifs.
* `agent` (worker) : exécute uniquement les conteneurs applicatifs et communique avec le serveur via le port `6443/TCP` (avec `8472/UDP` pour Flannel VXLAN en multi-nœud, `10250/TCP` pour les métriques kubelet et `2379-2380/TCP` pour `etcd` en haute disponibilité).


* **Cœur intégré (activé par défaut) :**
* `containerd` : runtime de conteneurs léger.
* `Flannel` : réseau virtuel (CNI VXLAN) pour la communication inter-pods.
* `CoreDNS` : résolution DNS interne du cluster.
* `kube-proxy` : routage réseau vers les pods.
* `metrics-server` et `helm-controller` : collecte des métriques (`kubectl top`) et déploiement de charts.


* **Add-ons optionnels (désactivables via `disable` dans `config.yaml` ou `--disable`) :**
* `Traefik` : Ingress controller par défaut pour exposer les services HTTP/HTTPS.
* `ServiceLB` (`klipper-lb`) : crée des pods `svclb-*` sur les nœuds pour exposer les services de type `LoadBalancer` sur machine nue (attention aux conflits de ports 80/443 avec Traefik).
* `local-path` (`local-path-provisioner`) : provisionnement de volumes persistants sur le disque local.



---

### Stockage d'état (Datastore) et haute disponibilité

| Mode | Usage recommandé | Fonctionnement et particularités |
| --- | --- | --- |
| **SQLite (`kine`)** | Mono-serveur, lab, dev | Par défaut via l'adaptateur `kine` (`/var/lib/rancher/k3s/server/db/state.db`). Simple et sans dépendance externe, mais non adapté à la HA. |
| **etcd intégré** | Haute disponibilité (3+ serveurs) | Activé uniquement sur le premier serveur avec `--cluster-init` (`cluster-init: true`). Réplication Raft : prévoir un nombre impair de serveurs (3, 5, 7) pour maintenir le quorum. |
| **Datastore externe** | Infrastructure existante | Connexion à une base MySQL, PostgreSQL ou à un cluster `etcd` externe.

 |

---

### Déploiement et configuration opérationnelle

* **Installation et fichiers clés :**
* Script officiel à télécharger, inspecter puis exécuter (`curl -sfL [https://get.k3s.io](https://get.k3s.io) -o k3s-install.sh`, puis `sh k3s-install.sh` ; ajout des variables `K3S_URL` et `K3S_TOKEN` sur un agent à partir du `node-token` du serveur).
* Fichiers principaux sur un serveur : `/etc/rancher/k3s/k3s.yaml` (kubeconfig admin, à garder en `0600` et ne jamais versionner), `/etc/rancher/k3s/config.yaml` (à créer), `/etc/rancher/k3s/registries.yaml` et `/var/lib/rancher/k3s/server/node-token`.


* **Configuration déclarative (`config.yaml` et `registries.yaml`) :**
* `config.yaml` : centralise les paramètres (`write-kubeconfig-mode`, `disable`, `tls-san` pour ajouter les IP/DNS au certificat de l'API server, `kubelet-arg`, `cluster-init`, `etcd-expose-metrics`) et impose un redémarrage du service (`systemctl restart k3s`).
* `registries.yaml` : définit les miroirs (`mirrors`) pour rediriger des registries (ex. `docker.io`) vers un cache local et les authentifications/TLS (`configs`) vers des registries privés (en respectant la clé exacte avec le port si présent), avec redémarrage de `k3s` ou `k3s-agent`.


* **Outils intégrés et maintenance :**
* Commandes embarquées : `k3s kubectl`, `k3s crictl` (inspection bas niveau directement sur `containerd`), `k3s ctr -n k8s.io` et `k3s check-config`.
* Diagnostic et exploitation : vérifier d'abord `systemctl status k3s` et `journalctl -u k3s -f` avant `kubectl get nodes` / `pods -A` / `events`. Utiliser `k3s-killall.sh` pour nettoyer un arrêt bloqué sans perdre les données, `k3s-uninstall.sh` / `k3s-agent-uninstall.sh` pour désinstaller, et `k3s etcd-snapshot` + `k3s server-cluster-reset` pour la sauvegarde et la restauration en mode HA.





---

### Bonnes pratiques en production et alternatives

* **Sécurité et fiabilité :** protéger l'accès au port `6443`, effectuer la rotation des tokens, appliquer des `NetworkPolicy` et un `RBAC` restrictif (éviter `cluster-admin`), placer un load balancer devant les serveurs HA, configurer les `requests`/`limits` et automatiser les sauvegardes `etcd`.
* **Comparatif rapide :**
* **K3s :** service système Linux natif sur VM ou serveur physique, orienté clusters persistants, edge/IoT et production légère.
* **Kind / Minikube :** clusters encapsulés dans des conteneurs Docker ou des VMs, adaptés au développement local et aux tests/CI éphémères.
* **Kubernetes standard (`kubeadm`, services cloud managés) :** composants distribués complets pour des infrastructures plus vastes et multi-équipes.

### Références

- [K3s](https://k3s.io/)
- https://www.stephane-robert.info/docs/conteneurs/orchestrateurs/k3s/
