Cette vidéo de TechWorld with Nana explique Kubernetes en partant des problèmes concrets que l'outil résout plutôt que de lister ses composants de manière abstraite.

### Les trois problèmes fondamentaux résolus par Kubernetes

* **Le plantage d'application:** Si un conteneur plante [[00:46](https://www.youtube.com/watch?v=Xv9dnKHO8tg&t=46)] à trois heures du matin, Kubernetes détecte l'incident et le redémarre automatiquement [[00:54](https://www.youtube.com/watch?v=Xv9dnKHO8tg&t=54)].
* **La gestion de la charge et de la mise à l'échelle:** Lorsque le trafic augmente, il permet de lancer plusieurs copies [[01:12](https://www.youtube.com/watch?v=Xv9dnKHO8tg&t=72)] d'une application pour répartir les requêtes, puis de réduire la voilure [[01:20](https://www.youtube.com/watch?v=Xv9dnKHO8tg&t=80)] lorsque le trafic baisse.
* **L'orchestration sur plusieurs serveurs:** Face à un cluster de serveurs [[01:35](https://www.youtube.com/watch?v=Xv9dnKHO8tg&t=95)], Kubernetes répartit automatiquement [[02:07](https://www.youtube.com/watch?v=Xv9dnKHO8tg&t=127)] les charges sans intervention manuelle.

### Les concepts clés et le fonctionnement

* **Pod:** La plus petite unité déployable [[02:29](https://www.youtube.com/watch?v=Xv9dnKHO8tg&t=149)] dans Kubernetes, qui héberge généralement un conteneur d'application.
* **Nœud (Node):** Représente une machine ou un serveur physique ou virtuel au sein du cluster [[02:37](https://www.youtube.com/watch?v=Xv9dnKHO8tg&t=157)].
* **État désiré (Desired State):** Le principe central repose sur la déclaration de ce que l'on souhaite obtenir (par exemple, dix copies d'une application) [[02:45](https://www.youtube.com/watch?v=Xv9dnKHO8tg&t=165)].
* **Boucle de réconciliation:** Kubernetes compare en permanence [[03:02](https://www.youtube.com/watch?v=Xv9dnKHO8tg&t=182)] la réalité du système à l'état désiré et corrige automatiquement [[03:09](https://www.youtube.com/watch?v=Xv9dnKHO8tg&t=189)] les écarts (en recréant un pod défaillant, par exemple).

[https://www.youtube.com/watch?v=Xv9dnKHO8tg](http://www.youtube.com/watch?v=Xv9dnKHO8tg)
