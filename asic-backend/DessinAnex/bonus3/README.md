# Script d'automatisation ASIC PRESENT

Ce document explique comment utiliser `auto_script.py` pour automatiser la synthèse, la simulation, l'estimation de puissance et la génération des métriques finales du design PRESENT.

## 1. Objectif

Le script permet de :

- modifier automatiquement `CLK_PERIOD` et `UNROLL_FCTR` dans `design/design_conf/design_def.tcl` ;
- lancer la synthèse avec `make syn` ;
- extraire le slack, l'aire et les violations temporelles depuis le rapport QoR ;
- lancer la simulation fonctionnelle avec `make sim` ;
- extraire le nombre de cycles depuis le texte affiché par la simulation ;
- lancer l'estimation de puissance avec `make eval_power` ;
- générer une ligne de résultats prête à être utilisée dans le rapport.

## 2. Structure attendue du projet

Le script doit être placé à la racine du projet :

```text
project_root/
├── auto_script.py
├── design/
│   └── design_conf/
│       └── design_def.tcl
├── syn/
├── sim/
└── sim_post_syn/
```

Les variables suivantes doivent exister dans `design_def.tcl` :

```tcl
defGlobalVar CLK_PERIOD 1000000
defGlobalVar UNROLL_FCTR 1
```

## 3. Commandes principales

### Recherche automatique du meilleur clock

```bash
python3 auto_script.py \
  --mode search \
  --unroll-fctr 1 \
  --start 400000
```

Ce mode cherche automatiquement le plus petit `CLK_PERIOD` valide, puis lance la simulation et l'estimation de puissance.

### Test direct avec un clock donné

```bash
python3 auto_script.py \
  --mode single \
  --unroll-fctr 1 \
  --clk-period 1000000
```

Ce mode ne fait pas de recherche. Il teste directement le couple `UNROLL_FCTR` / `CLK_PERIOD` fourni.

### Comparaison de plusieurs valeurs de `UNROLL_FCTR`

```bash
python3 auto_script.py \
  --mode sweep \
  --unroll-list 1,2,4,8,16 \
  --start 400000
```

Ce mode répète le flot pour plusieurs valeurs de `UNROLL_FCTR` et génère un CSV comparatif.

## 4. Extraction des cycles

Le nombre de cycles est extrait uniquement depuis le output de :

```bash
cd sim
make sim
```

Le script cherche des lignes de ce type :

```text
---- clock period 1000000
Unrolled   1 times
(time 41500 NS) Assertion ... has passed
(time 75500 NS) Assertion ... has passed
```

Il calcule ensuite :

```text
delta = 75500 NS - 41500 NS = 34000 NS
cycles = delta / clock_period
cycles = 34000000 ps / 1000000 ps = 34
```

Le script ne fait pas de fallback avec `64 / UNROLL`. Si les assertions ne sont pas trouvées, il s'arrête avec une erreur.

## 5. Métriques calculées

Le script génère les métriques suivantes :

| Colonne | Description |
|---|---|
| `UNROLL` | facteur d'unroll utilisé |
| `Tclk_ps` | période d'horloge en ps |
| `fmax_MHz` | fréquence maximale en MHz |
| `Cycles` | nombre de cycles par chiffrement |
| `Aire_T_um2` | aire totale du circuit |
| `Puissance_mW` | puissance totale en mW |
| `Top_ns` | temps par opération en ns |
| `Debit_Mcrypto_s` | débit en Mcrypto/s |
| `DPP_pJ_op` | énergie par opération en pJ/op |
| `Slack_ps` | slack final en ps |

Formules utilisées :

```text
fmax_MHz = 1e6 / Tclk_ps
Top_ns = Cycles × Tclk_ps / 1000
Debit_Mcrypto_s = 1000 / Top_ns
DPP_pJ_op = Puissance_mW × Top_ns
```

## 6. Fichiers générés

Les résultats sont placés dans :

```text
auto_results/
```

Pour chaque exécution, le script génère notamment :

```text
summary.json
final_metrics.csv
final_metrics_latex_row.tex
cycle_calculation_details.json
clk_search_history.csv
logs/
```

Fichiers les plus utiles :

- `final_metrics.csv` : ligne finale avec les métriques pour le rapport ;
- `summary.json` : résumé complet de l'exécution ;
- `cycle_calculation_details.json` : détail du calcul des cycles ;
- `final_metrics_latex_row.tex` : ligne LaTeX prête à coller dans un tableau.

## 7. Options utiles

### Ne pas lancer la puissance

```bash
python3 auto_script.py --mode single --unroll-fctr 1 --clk-period 1000000 --skip-power
```

### Restaurer le fichier de configuration à la fin

```bash
python3 auto_script.py --mode single --unroll-fctr 1 --clk-period 1000000 --restore-config
```

### Forcer manuellement le nombre de cycles

```bash
python3 auto_script.py --mode single --unroll-fctr 1 --clk-period 1000000 --cycles 34
```

Cette option est utile uniquement pour debuguer. Pour les résultats finaux, il est préférable de laisser le script extraire les cycles depuis la simulation.

## 8. Exemple de sortie attendue

```text
================ FINAL REPORT METRICS ================
UNROLL                 : 1
Tclk                   : 1000000 ps
fmax                   : 1.000 MHz
Cycles                 : 34
Area total             : 4075.129 um2
Power                  : 0.003147 mW
Top                    : 34000.000 ns
Throughput             : 0.029412 Mcrypto/s
DPP                    : 106.987800 pJ/op
Slack                  : 398620.1 ps
Cycle source           : assertion_time_delta_from_make_sim_output
======================================================
```
