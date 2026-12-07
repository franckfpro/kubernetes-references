Cette vidéo de ByteByteGo explique les fondamentaux de **Kubernetes (K8s)**, la plateforme open source d'orchestration de conteneurs issue du système Borg de Google [[00:10](https://www.youtube.com/watch?v=TlHvYWVUZyc&t=10)].

## 1. Architecture d'un cluster Kubernetes

Un cluster Kubernetes se compose d'un ensemble de machines appelées **nœuds** [[01:00](https://www.youtube.com/watch?v=TlHvYWVUZyc&t=60)], divisés en deux parties principales :

* **Le Plan de contrôle (Control Plane) :** Il gère l'état global du cluster [[01:12](https://www.youtube.com/watch?v=TlHvYWVUZyc&t=72)] et comprend :
* **API Server :** L'interface d'administration qui expose une API REST [[02:11](https://www.youtube.com/watch?v=TlHvYWVUZyc&t=131)].
* **etcd :** Une base de données clé-valeur distribuée qui stocke l'état persistant du cluster [[02:22](https://www.youtube.com/watch?v=TlHvYWVUZyc&t=142)].
* **Scheduler :** Il attribue les pods aux différents nœuds en fonction des ressources disponibles [[02:40](https://www.youtube.com/watch?v=TlHvYWVUZyc&t=160)].
* **Controller Manager :** Il supervise les différents contrôleurs (gestion des réplicas, mises à jour progressives) [[02:54](https://www.youtube.com/watch?v=TlHvYWVUZyc&t=174)].


* **Les nœuds de travail (Worker Nodes) :** Ils exécutent les applications conteneurisées à l'intérieur de **pods** (la plus petite unité déployable, qui héberge un ou plusieurs conteneurs) [[01:25](https://www.youtube.com/watch?v=TlHvYWVUZyc&t=85)]. Chaque nœud comprend :
* **Kubelet :** Un agent qui communique avec le plan de contrôle pour maintenir l'état souhaité des pods [[03:20](https://www.youtube.com/watch?v=TlHvYWVUZyc&t=200)].
* **Container Runtime :** Le moteur qui lance, arrête et gère les conteneurs [[03:38](https://www.youtube.com/watch?v=TlHvYWVUZyc&t=218)].
* **Kube-proxy :** Le proxy réseau qui gère le routage du trafic et l'équilibrage de charge (load balancing) entre les pods [[03:50](https://www.youtube.com/watch?v=TlHvYWVUZyc&t=230)].



---

## 2. Avantages et inconvénients

* **Les points forts :** Scalabilité, haute disponibilité, mécanismes d'auto-guérison (self-healing), déploiements continus et portabilité multi-cloud [[04:15](https://www.youtube.com/watch?v=TlHvYWVUZyc&t=255)].
* **Les points faibles :** Une complexité de configuration élevée et un coût en ressources important, ce qui peut être excessif pour les petites structures [[04:55](https://www.youtube.com/watch?v=TlHvYWVUZyc&t=295)].

---

## 3. Alternative pour les structures intermédiaires

Pour s'affranchir de la gestion complexe du plan de contrôle, l'utilisation de services gérés dans le cloud (comme **EKS** chez AWS, **GKE** sur Google Cloud ou **AKS** sur Azure) constitue une alternative adaptée pour les équipes de taille moyenne [[05:30](https://www.youtube.com/watch?v=TlHvYWVUZyc&t=330)].

[Lien de la vidéo](http://www.youtube.com/watch?v=TlHvYWVUZyc)
