Cette vidéo explique les principes de la haute disponibilité (HA) pour Kubernetes en production, en se concentrant sur le plan de contrôle (*control plane*) et la base de données de stockage `etcd`.

* **Le point de défaillance unique :** Le plan de contrôle (comprenant l'API server, le scheduler et le controller manager) est le cerveau du cluster. Posséder une seule instance crée un risque majeur de panne générale [[00:22](https://www.youtube.com/watch?v=Qn3YvztHjMg&t=22)].
* **Topologie `Stacked etcd` (Empilée) :**
* **Fonctionnement :** Les composants du plan de contrôle et la base de données `etcd` cohabitent sur les mêmes nœuds [[02:18](https://www.youtube.com/watch?v=Qn3YvztHjMg&t=138)]. C'est l'approche par défaut de l'outil `kubeadm` [[02:08](https://www.youtube.com/watch?v=Qn3YvztHjMg&t=128)].
* **Avantages :** Installation et gestion quotidienne plus simples [[02:44](https://www.youtube.com/watch?v=Qn3YvztHjMg&t=164)].
* **Inconvénients :** Couplage fort ; la perte d'un nœud entraîne la perte simultanée d'un composant de contrôle et d'un membre `etcd` [[03:13](https://www.youtube.com/watch?v=Qn3YvztHjMg&t=193)]. Nécessite un minimum de **3 nœuds** [[03:36](https://www.youtube.com/watch?v=Qn3YvztHjMg&t=216)].


* **Topologie `External etcd` (Externe) :**
* **Fonctionnement :** La base de données `etcd` s'exécute sur un ensemble de machines dédié et totalement séparé des nœuds du plan de contrôle [[04:06](https://www.youtube.com/watch?v=Qn3YvztHjMg&t=246)].
* **Avantages :** Résilience accrue, car la perte d'une machine a un impact moindre sur l'ensemble [[04:37](https://www.youtube.com/watch?v=Qn3YvztHjMg&t=277)].
* **Inconvénients :** Complexité et coût accrus, nécessitant au minimum **6 hôtes** (3 pour le plan de contrôle et 3 pour `etcd`) [[05:12](https://www.youtube.com/watch?v=Qn3YvztHjMg&t=312)].


* **Conclusion :** Le choix dépend des priorités du projet : l'approche empilée privilégie la simplicité [[06:14](https://www.youtube.com/watch?v=Qn3YvztHjMg&t=374)], tandis que l'approche externe cible les environnements critiques nécessitant une haute résilience [[06:20](https://www.youtube.com/watch?v=Qn3YvztHjMg&t=380)].

Lien de la vidéo : [Kubernetes High Availability (HA) Explained | Control Plane, etcd & Production Best Practices](https://www.youtube.com/watch?v=Qn3YvztHjMg)
