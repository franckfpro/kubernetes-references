Ce cours complet d'introduction à **Kubernetes**, dispensé par TechWorld with Nana, dure un peu plus de trois heures et demie. Il alterne explications théoriques animées et démonstrations pratiques.

Voici un résumé structuré des grands chapitres abordés dans la vidéo :

### 1. Introduction et concepts fondamentaux (00:00 [[02:22](https://www.youtube.com/watch?v=X48VuDVv0do&t=142)])

* **Définition :** Kubernetes (K8s) est un système open source d'orchestration de conteneurs (initialement créé par Google) qui permet de gérer des applications composées de centaines ou de milliers de conteneurs à travers différents environnements (physiques, virtuels, cloud ou hybrides).
* **Problématiques résolues :** L'essor des architectures microservices et des conteneurs a complexifié le déploiement à grande échelle. Kubernetes répond aux besoins de **haute disponibilité** (absence de temps d'arrêt), de **scalabilité** (performance et montée en charge) et de **reprise après sinistre** (disaster recovery).

### 2. Architecture et composants principaux de Kubernetes (05:20 [[34:47](https://www.youtube.com/watch?v=X48VuDVv0do&t=2087)])

* **Pod :** La plus petite unité de Kubernetes, qui sert de couche d'abstraction autour d'un ou plusieurs conteneurs.
* **Services et Ingress :** Permettent la mise en réseau et l'accès aux applications (en interne et en externe).
* **ConfigMaps et Secrets :** Gèrent la configuration et les données sensibles de manière découplée du code.
* **Volumes et StatefulSets :** Permettent la persistance des données et la gestion d'applications stateful (comme les bases de données).
* **Architecture globale :** Dissociation entre les **Worker Nodes** (les serveurs exécutant les charges de travail via des pods) et le **Master Node** (le "cerveau" du cluster comprenant l'API Server, le Scheduler, le Controller Manager et etcd).

### 3. Pratique locale, CLI et fichiers de configuration (00:34:47 [[02:01:52](https://www.youtube.com/watch?v=X48VuDVv0do&t=7312)])

* **Minikube et Kubectl :** Installation d'un cluster Kubernetes local de test avec Minikube et utilisation de l'outil en ligne de commande `kubectl`.
* **Commandes principales :** Création, inspection, débogage et suppression de pods ou de déploiements.
* **Fichiers YAML :** Utilisation de configurations déclaratives pour définir et déployer des composants.
* **Projet pratique :** Déploiement complet d'une application de test combinant **MongoDB** et **MongoExpress** en local.

### 4. Notions avancées et mise en réseau (02:01:52 [[03:36:55](https://www.youtube.com/watch?v=X48VuDVv0do&t=13015)])

* **Namespaces :** Organisation et isolation logique des composants au sein d'un même cluster.
* **Ingress :** Gestion centralisée et routage du trafic HTTP/HTTPS entrant vers les services internes.
* **Helm :** Gestionnaire de paquets pour Kubernetes, facilitant le déploiement d'applications complexes.
* **Persistance et types de services :** Approfondissement des volumes de stockage, des StatefulSets pour les bases de données, ainsi que des différents types de services (`ClusterIP`, `NodePort` et `LoadBalancer`).

Lien vers la ressource : [Kubernetes Tutorial for Beginners [FULL COURSE in 4 Hours]](http://www.youtube.com/watch?v=X48VuDVv0do)
