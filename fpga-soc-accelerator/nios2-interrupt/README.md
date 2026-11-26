Exemple de projet illustrant l'utilisation des interruptions sur un Nios2.

Cet exemple utilise la plateforme matérielle d'exemple "Computer_System" pour la carte DE1-SoC.
Voir ici `/comelec/softs/opt/altera/current/University_Program/Computer_Systems/DE1-SoC/`

L'exemple se trouve dans le répertoire `project`

- Le répertoire `src`
   * les sources de l'exemple
      * `interrupt_example.c` le main
      * `address_map_nios2.h` définition des adresses des périphériques
      * plus des exemples d'initialisation de périphériques (timer,gpio)
- Le répertoire `lib`
   * code de démarrage et de gestion des exceptions
      * le crt0 est repris de la newlib, juste pour ne pas avoir à la recompiler avec les symboles de debug
      * `nios2_jtag_uart.c` fourni le support des I/O à travers la jtag uart (polling)
      * `nios2_irq` pour gérer les interruptions (activer/désactiver/enregistrer des handlers)
         * la gestion des interruptions est purement logicielle
- Le répertoire `build`
   * C'est ici qu'on compile et qu'on lance gdb
   * Un makefile, un ldscript et un script d'initialisation pour gdb
   * Les cibles principales du makefile:
      *  par défaut, construit l'exécutable
      * `fpga-conf` reconfigure le FPGA (**doit être fait avant de commencer une session de dubug**)
      * `terminal` attache un terminal à la jtag-uart du Nios
      * `gdb-server` s'attache à l'interface jtag et démarre un serveur gdb
      * `debug` démarre gdb, s'attache au serveur et charge le programme (voir gdbscript).


# Comment adapter à son système

Dans le makefile, modifier les éléments suivant:

- `_JTAG_UART_BASE` adresse de base de la jtag-uart.
  S'il n'est pas défini, le code gérant les I/O à travers la jtag-uart, n'est pas compilé.
- L'organisation de la mémoire:
   * `nasys_stack_top` : le haut de la pile (typiquement ram-base + ram-size)
   * `nasys_program_mem` : la position du programme en mémoire (le début de la section .text)
   * `nasys_data_mem` : la position des data en mémoire (si identique à `nasys_program_mem` les sections sont mises à la suite).
   * `.reset` : la position du code de reset
   * `.exceptions` : la position du code des interruptions


# Références:

- interrupt_example_c [Univ. Prog](/comelec/softs/opt/altera/current/University_Program/Computer_Systems/DE1-SoC/DE1-SoC_Computer/app_software_nios2_C/interrupt_example)
- interrupt_example_s [Univ. Prog](/comelec/softs/opt/altera/current/University_Program/Computer_Systems/DE1-SoC/DE1-SoC_Computer/app_software_nios2_asm/interrupt_example)
- n2cpu_nii5v1.pdf [Web](https://www.altera.com/en_US/pdfs/literature/hb/nios2/n2cpu_nii5v1.pdf)

Voir aussi le répertoire Doc.
