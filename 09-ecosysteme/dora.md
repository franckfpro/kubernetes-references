Les **indicateurs DORA** (issus des travaux de recherche *DevOps Research and Assessment*) mesurent la performance de livraison logicielle et la stabilité des applications en production. Ils permettent d'évaluer l'équilibre entre **vélocité** (capacité à livrer vite et souvent) et **stabilité** (capacité à préserver la fiabilité en production et à réparer rapidement).

---

## Les 4 indicateurs fondamentaux

| Indicateur | Dimension | Ce qu'il mesure en production | Ce qu'il révèle |
| --- | --- | --- | --- |
| **Fréquence de déploiement** (*Deployment Frequency*) | Vélocité | Nombre de mises en production réussies sur une période donnée. | La taille des lots livrés et la fluidité du pipeline de mise en production. |
| **Délai d'exécution des changements** (*Lead Time for Changes*) | Vélocité | Temps écoulé entre un *commit* de code et son exécution effective en production. | La réactivité de la chaîne de build, de test et de validation. |
| **Taux d'échec des changements** (*Change Failure Rate*) | Stabilité | Pourcentage de déploiements en production provoquant une dégradation, un incident ou nécessitant un correctif / retour arrière. | La robustesse des tests automatisés, des environnements et des revues. |
| **Temps de rétablissement** (*Failed Deployment Recovery Time* / *MTTR*) | Stabilité | Temps nécessaire pour restaurer le service normal après un incident ou un déploiement défaillant en production. | L'efficacité de l'observabilité, du diagnostic et des procédures de reprise. |

---

## Application à la gestion d'applications en production

* **Pilotage sans angles morts:** coupler vélocité et stabilité évite de privilégier la rapidité au détriment de la disponibilité, ou de bloquer les mises en production par excès de prudence.
* **Analyse des goulots d'étranglement:** un délai de changement long pointe souvent vers des validations manuelles ou des tests lents, tandis qu'un temps de rétablissement élevé signale un manque de télémétrie, d'alertes actionnables ou de procédures de *rollback*.
* **Lecture contextuelle:** ces métriques s'interprètent par produit ou périmètre applicatif, jamais pour comparer arbitrairement des équipes aux contraintes techniques ou réglementaires différentes.
