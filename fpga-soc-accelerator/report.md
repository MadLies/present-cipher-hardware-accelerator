# Analyse des ressources utilisées — Accélérateur PRESENT ECB/CBC

## Contexte

Cette section présente l'analyse de taille matérielle du SoC final intégrant l'accélérateur cryptographique PRESENT avec support des modes **ECB** et **CBC**.

Les données proviennent du rapport Quartus, principalement des sections :

- `Fitter Resource Usage Summary`
- `Resource Utilization by Entity`

L'objectif est de comparer la taille de l'accélérateur avec les autres composants du système, notamment le processeur **Nios II**, l'interconnexion Avalon, la mémoire embarquée, le timer et le JTAG UART.

---

## 1. Utilisation globale des ressources du FPGA

Pour la version finale du SoC, Quartus indique les ressources globales suivantes :

| Ressource | Utilisation | Pourcentage |
|---|---:|---:|
| M10K blocks | 143 / 397 | 36 % |
| Total block memory bits | 1,087,552 / 4,065,280 | 27 % |
| Total block memory implementation bits | 1,464,320 / 4,065,280 | 36 % |
| DSP blocks | 3 / 87 | 3 % |
| Global clocks | 1 / 16 | 6 % |
| JTAG blocks | 1 / 1 | 100 % |

Le design utilise donc une partie importante de la mémoire embarquée, principalement à cause de la mémoire on-chip et des caches du Nios II. En revanche, l'utilisation des DSP reste très faible : seulement **3 blocs DSP sur 87**, soit environ **3 %**.

L'accélérateur PRESENT n'utilise ni mémoire embarquée ni blocs DSP. Son coût matériel se situe donc principalement en logique combinatoire et en registres.

---

## 2. Ressources par composant du SoC

La table suivante résume l'utilisation des ressources par composant principal du système.

| Composant | Logic / ALMs | Registres | Memory bits | DSP |
|---|---:|---:|---:|---:|
| Design complet `DE1_SoC` | 2708 | 2903 | 1,087,552 | 3 |
| Système Platform Designer `accelerator_system:u0` | 2594 | 2820 | 1,087,552 | 3 |
| Processeur `Nios II` | 1405 | 1580 | 62,528 | 3 |
| Interconnexion Avalon `mm_interconnect_0` | 372 | 170 | 0 | 0 |
| JTAG UART | 116 | 113 | 1024 | 0 |
| Mémoire on-chip | 41 | 2 | 1,024,000 | 0 |
| Timer | 108 | 120 | 0 | 0 |
| Accélérateur PRESENT ECB/CBC `avalon_accel_0` | 546 | 819 | 0 | 0 |
| Cœur PRESENT interne | 225 | 199 | 0 | 0 |
| Datapath PRESENT | 216 | 192 | 0 | 0 |
| Contrôle PRESENT | 9 | 7 | 0 | 0 |

---

## 3. Pourcentage par rapport au design complet

En prenant comme référence le design complet :

- **2708 ressources logiques**
- **2903 registres**

on obtient les pourcentages suivants :

| Composant | % Logic / ALMs | % Registres |
|---|---:|---:|
| Nios II | 51.88 % | 54.43 % |
| Accélérateur PRESENT ECB/CBC | 20.16 % | 28.21 % |
| Interconnexion Avalon | 13.74 % | 5.86 % |
| JTAG UART | 4.28 % | 3.89 % |
| Timer | 3.99 % | 4.13 % |
| Mémoire on-chip | 1.51 % | 0.07 % |
| Cœur PRESENT seul | 8.31 % | 6.86 % |

Le composant dominant du système est le processeur **Nios II**, qui représente environ **51.9 %** de la logique totale et **54.4 %** des registres du design complet.

L'accélérateur PRESENT ECB/CBC représente environ **20.2 %** de la logique totale et **28.2 %** des registres. Il reste donc significativement plus petit que le processeur Nios II en logique, mais son utilisation en registres est non négligeable à cause de la logique de contrôle, des registres Avalon, des compteurs, des registres internes de données et de la FSM.

---

## 4. Analyse interne de l'accélérateur

L'accélérateur complet utilise :

| Ressource | Valeur |
|---|---:|
| Logic / ALMs | 546 |
| Registres | 819 |
| Memory bits | 0 |
| DSP | 0 |

À l'intérieur de l'accélérateur, le cœur PRESENT utilise :

| Ressource | Valeur |
|---|---:|
| Logic / ALMs | 225 |
| Registres | 199 |
| Memory bits | 0 |
| DSP | 0 |

On peut donc décomposer l'accélérateur comme suit :

| Partie de l'accélérateur | Logic / ALMs | % logique accélérateur | Registres | % registres accélérateur |
|---|---:|---:|---:|---:|
| Cœur PRESENT | 225 | 41.21 % | 199 | 24.30 % |
| Wrapper Avalon / DMA / FSM / registres | 321 | 58.79 % | 620 | 75.70 % |
| Total accélérateur | 546 | 100 % | 819 | 100 % |

Cette décomposition montre que le cœur cryptographique PRESENT ne représente qu'environ **41 %** de la logique de l'accélérateur et environ **24 %** de ses registres. Le reste correspond principalement à l'interface Avalon-MM, à la logique DMA, aux registres de configuration, aux compteurs, aux buffers internes et à la machine à états.

---

## 5. Impact du mode CBC

Le mode CBC ajoute peu de logique par rapport au mode ECB. En effet, l'extension CBC introduit principalement :

- deux registres de 32 bits pour stocker l'IV ;
- un registre interne de 64 bits pour conserver le bloc chiffré précédent ;
- un XOR de 64 bits entre le plaintext courant et le bloc précédent ;
- une petite modification de la FSM pour sélectionner l'entrée du chiffreur.

Le mode CBC ne modifie pas le cœur PRESENT lui-même. Il change uniquement la manière dont l'entrée du chiffreur est préparée :

```text
ECB : cipher_input = plaintext_block
CBC : cipher_input = plaintext_block XOR previous_cipher
```

Pour le premier bloc, `previous_cipher` est initialisé avec l'IV. Pour les blocs suivants, il est mis à jour avec le ciphertext du bloc précédent.

Ainsi, le surcoût matériel du CBC est attendu comme faible par rapport au coût total de l'accélérateur.

---

## 6. Comparaison qualitative avec les autres composants

Le processeur Nios II reste le composant dominant en logique et en registres. Il utilise également les trois blocs DSP du design, probablement à cause de la configuration matérielle du processeur.

L'interconnexion Avalon occupe une quantité de logique non négligeable, avec **372 ressources logiques**, mais relativement peu de registres comparée au Nios II et à l'accélérateur.

La mémoire on-chip domine très fortement l'utilisation mémoire avec **1,024,000 bits**, mais elle consomme très peu de logique et de registres dans le rapport par entité.

L'accélérateur PRESENT ECB/CBC occupe une surface modérée. Il représente environ un cinquième de la logique totale du design et un peu plus d'un quart des registres. En contrepartie, il permet d'obtenir une accélération très importante du chiffrement par rapport à l'exécution logicielle sur Nios II.

---

## 7. Texte de synthèse pour le rapport

Le SoC final intégrant l'accélérateur PRESENT en modes ECB et CBC utilise 2708 ressources logiques, 2903 registres, 1 087 552 bits mémoire et 3 blocs DSP. Le composant dominant en logique est le processeur Nios II, qui utilise 1405 ressources logiques et 1580 registres, soit environ 51,9 % de la logique totale et 54,4 % des registres du système.

L'accélérateur PRESENT utilise 546 ressources logiques et 819 registres, ce qui représente environ 20,2 % de la logique totale et 28,2 % des registres du SoC. Il n'utilise ni mémoire embarquée ni blocs DSP. Son coût matériel reste donc modéré par rapport au système complet, et il est significativement plus petit que le processeur Nios II en termes de logique.

À l'intérieur de l'accélérateur, le cœur cryptographique PRESENT utilise 225 ressources logiques et 199 registres. Cela représente environ 41,2 % de la logique de l'accélérateur et 24,3 % de ses registres. Le reste des ressources est principalement dû à l'interface Avalon-MM, à la logique DMA, aux registres de configuration, aux compteurs et à la machine à états.

L'extension CBC devrait avoir un surcoût matériel limité, car elle ajoute essentiellement deux registres de 32 bits pour l'IV, un registre interne de 64 bits pour le bloc chiffré précédent, un XOR de 64 bits et une petite modification de la FSM. Le cœur PRESENT n'est pas modifié par le mode CBC.

---

## 8. Remarque sur la comparaison entre versions

Les données présentées ici correspondent uniquement à la version finale **PRESENT ECB + CBC**. Pour réaliser une comparaison complète entre les différentes versions du module, il faudrait également relever les ressources de :

| Version | Logic / ALMs | Registres | Memory bits | DSP |
|---|---:|---:|---:|---:|
| PRESENT ECB + CBC | 546 | 819 | 0 | 0 |

Cela permettrait de quantifier précisément le coût de l'ajout du cœur PRESENT puis le coût additionnel du mode CBC.


---

## 9. Chemin critique et fréquence maximale de fonctionnement

Cette section présente l'analyse temporelle du SoC complet intégrant l'accélérateur PRESENT avec support des modes **ECB** et **CBC**. L'objectif est double :

- vérifier que le SoC respecte la fréquence de fonctionnement utilisée sur la maquette ;
- identifier le chemin critique du système et son lien avec l'accélérateur.

L'analyse temporelle a été réalisée dans Quartus avec le modèle **Slow 1200 mV 85°C**, qui correspond à une condition conservative pour l'analyse du *setup timing*. Ce modèle est utilisé pour estimer la fréquence maximale dans un cas défavorable.

---

### 9.1 Fréquence réelle de fonctionnement et fréquence maximale

Il est important de distinguer deux fréquences :

| Notion | Signification | Valeur dans ce projet |
|---|---|---:|
| Fréquence réelle de fonctionnement | Fréquence effectivement utilisée sur la maquette | 50 MHz |
| Fmax reportée par Quartus | Fréquence maximale estimée après placement/routage | 90.24 MHz |

Le système fonctionne avec l'horloge principale `clock_50`, de fréquence :

```text
f = 50 MHz
```

La période réelle d'un cycle est donc :

```text
T = 1 / f = 1 / 50 MHz = 20 ns
```

C'est cette fréquence réelle de **50 MHz** qui est utilisée pour convertir les cycles mesurés par le timer en temps réel. Par exemple :

```text
1 cycle = 20 ns
```

La fréquence maximale **Fmax** de Quartus ne sert pas à convertir les mesures de performance. Elle indique seulement jusqu'à quelle fréquence le design pourrait fonctionner tout en respectant les contraintes temporelles.

---

### 9.2 Fmax du SoC complet

Le SoC utilise l'horloge principale `clock_50`, correspondant à une fréquence cible de :

| Paramètre | Valeur |
|---|---:|
| Horloge principale | `clock_50` |
| Fréquence cible | 50 MHz |
| Période cible | 20 ns |
| Modèle temporel utilisé | Slow 1200 mV 85°C |

D'après le rapport **Fmax Summary** de Quartus, les fréquences maximales reportées sont :

| Clock | Fmax | Restricted Fmax |
|---|---:|---:|
| `clock_50` | 90.24 MHz | 90.24 MHz |
| `altera_reserved_tck` | 51.55 MHz | 51.55 MHz |

L'horloge importante pour le SoC est `clock_50`. Le signal `altera_reserved_tck` correspond au domaine JTAG interne et n'est pas le clock principal utilisé par le processeur Nios II et l'accélérateur.

Comme la fréquence maximale reportée pour `clock_50` est de **90.24 MHz**, elle est supérieure à la fréquence cible de **50 MHz**. Le SoC respecte donc la contrainte temporelle principale.

---

### 9.3 Analyse du slack

Le rapport **Setup Summary** indique le slack suivant :

| Clock | Setup slack | End Point TNS |
|---|---:|---:|
| `clock_50` | 8.918 ns | 0.000 |
| `altera_reserved_tck` | 10.300 ns | 0.000 |

Le slack de setup pour `clock_50` est positif :

```text
Setup slack = +8.918 ns
```

Un slack positif signifie que les signaux arrivent avant la limite imposée par la période d'horloge. Le design dispose donc d'une marge temporelle confortable pour fonctionner à 50 MHz.

Le **Total Negative Slack** est nul, ce qui indique qu'aucun chemin ne viole la contrainte de setup pour l'horloge principale.

---

### 9.4 Chemin critique global du SoC

Le pire chemin de setup identifié pour `clock_50` est le suivant :

| Élément | Valeur |
|---|---|
| Slack | 8.918 ns |
| From node | `accelerator_system:u0\|avalon_accel:avalon_accel_0\|block_idx[2]` |
| To node | `accelerator_system:u0\|...\|ram_block1a43~porta_address_reg9` |
| Launch clock | `clock_50` |
| Latch clock | `clock_50` |
| Relationship | 20.000 ns |
| Data arrival time | 14.317 ns |
| Data required time | 23.235 ns |
| Data delay | 10.523 ns |

Ce chemin critique part du registre `block_idx[2]` situé dans l'accélérateur `avalon_accel_0` et se termine dans un registre d'adresse de la mémoire on-chip. Il s'agit donc d'un chemin allant de la logique de contrôle/adressage de l'accélérateur vers la logique d'accès mémoire.

Autrement dit, le chemin critique global du SoC implique l'accélérateur, mais il ne se situe pas directement dans le cœur cryptographique PRESENT. Il est plutôt lié à :

- la FSM de l'accélérateur ;
- le compteur de blocs `block_idx` ;
- la génération des adresses source/destination ;
- l'accès mémoire via l'interface Avalon.

---

### 9.5 Analyse dans les modules

L'indication demandait d'analyser le chemin critique :

```text
dans le SoC complet et dans vos modules
```

Pour le SoC complet, le chemin critique identifié est :

```text
avalon_accel_0|block_idx[2]  →  ram_block1a43~porta_address_reg9
```

Ce chemin commence dans le module de l'accélérateur, mais se termine dans la mémoire on-chip. Il ne s'agit donc pas d'un chemin entièrement interne à `avalon_accel_0`.

Cela explique pourquoi un filtrage strict du type :

```text
-from *avalon_accel_0* -to *avalon_accel_0*
```

peut ne pas retourner de chemin critique significatif. Le pire chemin lié à l'accélérateur traverse la frontière entre l'accélérateur et un autre composant du SoC, en l'occurrence la mémoire.

Le cœur PRESENT lui-même ne semble donc pas être la principale limitation temporelle dans cette compilation. De même, la logique spécifique au mode CBC ne semble pas dominer le chemin critique.

---

### 9.6 Impact temporel du mode CBC

Le mode CBC ajoute principalement :

- deux registres de 32 bits pour l'IV ;
- un registre interne de 64 bits pour le bloc chiffré précédent ;
- un XOR de 64 bits avant l'entrée du chiffreur ;
- une légère modification de la FSM.

Cette logique ne modifie pas le cœur PRESENT. Elle intervient seulement dans la préparation de l'entrée du chiffreur :

```text
ECB : cipher_input = plaintext_block
CBC : cipher_input = plaintext_block XOR previous_cipher
```

Le chemin critique reporté ne se situe pas dans ce XOR CBC, mais dans la logique de contrôle/adressage entre l'accélérateur et la mémoire. On peut donc conclure que l'extension CBC n'a pas d'impact critique sur la fréquence maximale du SoC.

---

### 9.7 Cohérence avec les mesures de cycles

Les mesures de performance sont exprimées en cycles. Le timer utilisé dans le programme est configuré avec :

```text
TIMER_CLOCK_HZ = 50 000 000
```

Ainsi, la conversion utilisée par le code est :

```text
1 cycle = 1 / 50 MHz = 20 ns
```

Par exemple, si l'accélérateur prend `26,683` cycles pour chiffrer 1024 blocs en mode ECB, le temps réel correspondant est :

```text
26,683 × 20 ns = 533,660 ns = 533.66 µs
```

Cette conversion est cohérente avec la fréquence réelle `clock_50`. La Fmax de **90.24 MHz** n'est pas utilisée pour cette conversion, car le système ne fonctionne pas à 90.24 MHz sur la maquette ; cette valeur indique seulement la marge temporelle maximale estimée par Quartus.

---

### 9.8 Synthèse temporelle

| Élément | Résultat |
|---|---:|
| Fréquence réelle de fonctionnement | 50 MHz |
| Période réelle | 20 ns |
| Fmax reportée pour `clock_50` | 90.24 MHz |
| Setup slack pour `clock_50` | 8.918 ns |
| Total Negative Slack | 0.000 |
| Chemin critique | `avalon_accel_0\|block_idx[2]` → `ram_block1a43~porta_address_reg9` |
| Timing respecté ? | Oui |

Le SoC complet respecte la contrainte temporelle de 50 MHz. La fréquence maximale estimée par Quartus pour l'horloge principale est de **90.24 MHz**, ce qui donne une marge importante par rapport à la fréquence de fonctionnement réelle. Le chemin critique part de la logique de contrôle de l'accélérateur et se termine dans la logique d'adresse de la mémoire on-chip. L'accélérateur est donc impliqué dans le chemin critique global, mais le cœur PRESENT et l'extension CBC ne semblent pas constituer directement la limitation temporelle principale.

---

### 9.9 Texte de synthèse pour le rapport

L'analyse temporelle a été réalisée avec le modèle **Slow 1200 mV 85°C**, qui correspond à une condition conservative pour l'analyse du *setup timing*. Pour l'horloge principale du système, `clock_50`, Quartus reporte une fréquence maximale de **90.24 MHz**. Cette valeur est supérieure à la fréquence de fonctionnement utilisée sur la maquette, **50 MHz**, ce qui montre que le SoC respecte la contrainte temporelle.

Le pire slack de setup pour `clock_50` est positif, avec une valeur de **8.918 ns**. Le chemin critique global part du registre `block_idx[2]` situé dans le module `avalon_accel_0` et se termine dans un registre d'adresse de la mémoire on-chip, `ram_block1a43~porta_address_reg9`. Ce chemin correspond à la logique de contrôle et de génération d'adresse utilisée par l'accélérateur pour accéder à la mémoire via Avalon.

Ainsi, le chemin critique du SoC implique l'accélérateur, mais il ne semble pas être directement situé dans le cœur cryptographique PRESENT. La limitation de fréquence est plutôt liée à la logique de contrôle DMA, au compteur de blocs et au calcul d'adresse mémoire. Malgré cela, la marge temporelle reste confortable, car le système atteint une Fmax de **90.24 MHz** pour une fréquence cible de **50 MHz**.

---

## 10. Temps de traitement pour différentes tailles de données

Cette section analyse le temps de traitement de l'accélérateur PRESENT pour différentes tailles de données. Les mesures sont exprimées en nombre de cycles processeur. Les tests ont été réalisés pour les deux modes de chiffrement supportés par l'accélérateur :

- **ECB** : chaque bloc est chiffré indépendamment ;
- **CBC** : chaque bloc est combiné avec le bloc chiffré précédent avant chiffrement.

Un bloc PRESENT correspond à :

```text
1 bloc = 64 bits = 8 octets
```

L'objectif est d'observer l'évolution du nombre de cycles lorsque la taille des données augmente, puis de comparer l'exécution matérielle avec l'exécution logicielle sur le processeur Nios II.

---

### 10.1 Résultats expérimentaux

Les résultats obtenus sont les suivants :

| Mode | Blocs | Octets | Cycles HW | Cycles SW | Cycles/bloc HW | Cycles/bloc SW | Cycles/octet HW | Cycles/octet SW | Accélération |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| ECB | 1 | 8 | 100 | 36,588 | 100 | 36,588 | 12.50 | 4573.50 | 365.88× |
| ECB | 3 | 24 | 132 | 109,526 | 44 | 36,508 | 5.50 | 4563.58 | 829.74× |
| ECB | 8 | 64 | 270 | 291,919 | 33 | 36,489 | 4.21 | 4561.23 | 1081.18× |
| ECB | 16 | 128 | 483 | 583,916 | 30 | 36,494 | 3.77 | 4561.84 | 1208.93× |
| ECB | 64 | 512 | 1,717 | 2,336,852 | 26 | 36,513 | 3.35 | 4564.16 | 1361.00× |
| ECB | 256 | 2048 | 6,721 | 9,354,907 | 26 | 36,542 | 3.28 | 4567.82 | 1391.89× |
| ECB | 1024 | 8192 | 26,683 | 37,449,579 | 26 | 36,571 | 3.25 | 4571.48 | 1403.49× |



| Mode | Blocs | Octets | Cycles HW | Cycles SW | Cycles/bloc HW | Cycles/bloc SW | Cycles/octet HW | Cycles/octet SW | Accélération |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| CBC | 1 | 8 | 91 | 36,535 | 91 | 36,535 | 11.37 | 4566.87 | 401.48× |
| CBC | 3 | 24 | 129 | 109,466 | 43 | 36,488 | 5.37 | 4561.08 | 848.57× |
| CBC | 8 | 64 | 261 | 291,870 | 32 | 36,483 | 4.07 | 4560.46 | 1118.27× |
| CBC | 16 | 128 | 476 | 583,815 | 29 | 36,488 | 3.71 | 4561.05 | 1226.50× |
| CBC | 64 | 512 | 1,730 | 2,336,520 | 27 | 36,508 | 3.37 | 4563.51 | 1350.58× |
| CBC | 256 | 2048 | 6,726 | 9,353,399 | 26 | 36,536 | 3.28 | 4567.08 | 1390.63× |
| CBC | 1024 | 8192 | 26,688 | 37,444,726 | 26 | 36,567 | 3.25 | 4570.88 | 1403.05× |

---

### 10.2 Évolution du temps matériel

Le temps d'exécution matériel augmente de manière presque linéaire avec le nombre de blocs. Pour les petites tailles de données, le nombre de cycles par bloc est relativement élevé. Par exemple, en mode ECB, le chiffrement d'un seul bloc prend 100 cycles, soit 100 cycles par bloc.

Cette valeur élevée s'explique par le coût fixe associé à chaque lancement de l'accélérateur :

- configuration des registres Avalon ;
- initialisation des adresses source et destination ;
- écriture du nombre de blocs ;
- démarrage de l'accélérateur ;
- attente de la fin du traitement ;
- lecture du timer ;
- acquittement de l'accélérateur.

Lorsque le nombre de blocs augmente, ce coût fixe est amorti. Le nombre de cycles par bloc diminue alors progressivement et se stabilise autour de :

```text
≈ 26 cycles/bloc
```

pour les grandes tailles de données.

En mode ECB, on observe par exemple :

| Blocs | Cycles HW | Cycles/bloc HW |
|---:|---:|---:|
| 1 | 100 | 100 |
| 16 | 483 | 30 |
| 64 | 1,717 | 26 |
| 256 | 6,721 | 26 |
| 1024 | 26,683 | 26 |

Cela montre que le débit réel de l'accélérateur est mieux représenté par les mesures sur grandes tailles que par les mesures sur un seul bloc.

---

### 10.3 Modèle approximatif du coût matériel

Les résultats matériels peuvent être approximés par un modèle linéaire de la forme :

```text
Cycles HW ≈ coût fixe + coût par bloc × nombre de blocs
```

Pour les grandes tailles, le coût par bloc est proche de :

```text
26 cycles/bloc
```

En mode ECB, les mesures sont cohérentes avec un modèle approximatif :

```text
Cycles HW ≈ 62 + 26 × nombre_de_blocs
```

Par exemple, pour 1024 blocs :

```text
62 + 26 × 1024 = 26,686 cycles
```

La mesure réelle est :

```text
26,683 cycles
```

L'écart est très faible, ce qui confirme que le comportement de l'accélérateur est stable et prévisible lorsque la taille des données augmente.

---

### 10.4 Comparaison avec l'implémentation logicielle

L'implémentation logicielle exécutée sur le processeur Nios II est beaucoup plus coûteuse. Le nombre de cycles par bloc reste presque constant autour de :

```text
≈ 36,500 cycles/bloc
```

En mode ECB, les résultats logiciels sont par exemple :

| Blocs | Cycles SW | Cycles/bloc SW |
|---:|---:|---:|
| 1 | 36,588 | 36,588 |
| 16 | 583,916 | 36,494 |
| 64 | 2,336,852 | 36,513 |
| 256 | 9,354,907 | 36,542 |
| 1024 | 37,449,579 | 36,571 |

Cette valeur élevée s'explique par le fait que l'algorithme PRESENT doit être exécuté entièrement en logiciel : substitutions S-box, permutations, XOR, mise à jour de clé et boucles de rondes. Ces opérations nécessitent un grand nombre d'instructions sur le processeur Nios II.

À l'inverse, dans l'accélérateur matériel, les opérations du cœur PRESENT sont réalisées directement en logique matérielle, ce qui réduit fortement le nombre de cycles nécessaires par bloc.

---

### 10.5 Évolution de l'accélération

L'accélération est calculée avec la formule :

```text
speedup = cycles_software / cycles_hardware
```

Pour les petites tailles, l'accélération est plus faible, car le coût fixe de lancement de l'accélérateur représente une part importante du temps total. Pour un seul bloc, le speedup est déjà important, mais reste inférieur au gain observé sur de grandes tailles :

| Mode | Blocs | Accélération |
|---|---:|---:|
| ECB | 1 | 365.88× |
| ECB | 64 | 1361.00× |
| ECB | 1024 | 1403.49× |
| CBC | 1 | 401.48× |
| CBC | 64 | 1350.58× |
| CBC | 1024 | 1403.05× |

Lorsque la taille des données augmente, le speedup converge vers environ :

```text
≈ 1400×
```

Cette valeur correspond approximativement au rapport entre le coût logiciel par bloc et le coût matériel par bloc :

```text
36,500 / 26 ≈ 1400
```

Cela confirme que l'accélérateur apporte un gain très important pour le chiffrement de messages de plusieurs blocs.

---

### 10.6 Comparaison entre les modes ECB et CBC

Les temps d'exécution matériels des modes ECB et CBC sont très proches.

Pour 1024 blocs :

| Mode | Cycles HW | Cycles/bloc HW | Accélération |
|---|---:|---:|---:|
| ECB | 26,683 | 26 | 1403.49× |
| CBC | 26,688 | 26 | 1403.05× |

La différence entre ECB et CBC est seulement de :

```text
26,688 - 26,683 = 5 cycles
```

pour 1024 blocs. Cette différence est négligeable à l'échelle de la mesure.

Cela confirme que le mode CBC n'ajoute pas de coût temporel significatif en matériel. En effet, CBC ajoute principalement :

```text
cipher_input = plaintext_block XOR previous_cipher
```

ainsi qu'une mise à jour du registre `previous_cipher` après chaque bloc. Le XOR de 64 bits est une opération combinatoire simple et ne domine pas le temps de traitement. Le cœur PRESENT reste inchangé.

---

### 10.7 Synthèse

Les mesures montrent que le temps de traitement matériel est presque linéaire avec le nombre de blocs. Pour les grandes tailles de données, l'accélérateur atteint un régime stable d'environ **26 cycles par bloc de 64 bits**.

L'implémentation logicielle sur Nios II nécessite environ **36,500 cycles par bloc**, ce qui explique l'accélération très importante obtenue par le matériel. Le speedup augmente avec la taille des données, car le coût fixe de lancement de l'accélérateur est amorti, puis se stabilise autour de **1400×**.

Les modes ECB et CBC présentent des performances quasiment identiques. Le mode CBC n'introduit pas de surcoût mesurable important, car il ajoute seulement un XOR de 64 bits et une mise à jour de registre avant le chiffrement PRESENT. Ces résultats montrent que l'extension CBC améliore le mode de fonctionnement cryptographique sans dégrader significativement les performances de l'accélérateur.

---

### 10.8 Texte de synthèse pour le rapport

Le temps de traitement augmente de manière presque linéaire avec le nombre de blocs chiffrés. Pour les petites tailles de données, le coût fixe lié à la configuration de l'accélérateur, au démarrage du calcul, à l'attente de la fin du traitement et à la lecture du timer est significatif. Ainsi, le nombre de cycles par bloc est élevé pour un seul bloc.

Lorsque le nombre de blocs augmente, ce coût fixe est amorti. On observe alors que l'accélérateur atteint un régime stable d'environ **26 cycles par bloc de 64 bits**, aussi bien en mode ECB qu'en mode CBC.

L'implémentation logicielle exécutée sur le processeur Nios II nécessite environ **36,500 cycles par bloc**. Le gain obtenu par l'accélérateur augmente donc avec la taille des données et se stabilise autour de **1400×** pour les grandes tailles.

Les modes ECB et CBC présentent des temps d'exécution très proches en matériel. Pour 1024 blocs, le mode ECB nécessite **26,683 cycles**, tandis que le mode CBC nécessite **26,688 cycles**. Cette différence de seulement **5 cycles** montre que le surcoût du mode CBC est négligeable. Cela s'explique par le fait que CBC ajoute principalement un XOR de 64 bits et la mise à jour d'un registre contenant le bloc chiffré précédent, sans modifier le cœur PRESENT lui-même.
