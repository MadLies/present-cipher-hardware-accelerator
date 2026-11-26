# PRESENT block cipher hardware accelerator (FPGA SoC + ASIC flow)

A hardware implementation of the **PRESENT** lightweight block cipher, integrated into a full system-on-chip, with an ASIC implementation study.

## `fpga-soc-accelerator/`: SoC on Intel DE1-SoC
- PRESENT encryption core in SystemVerilog (`present-bloc-cipher/`) with a C reference model (`present-bloc-cipher/C/`) for verification.
- **Avalon memory-mapped accelerator** (`avalon_accel/`) supporting the **ECB and CBC** modes of operation, with DMA access and a validation testbench (`dma-validation-sim/`).
- Integration with a **Nios II** soft processor in Platform Designer, including interrupt-driven C drivers (`nios2-interrupt/`).
- Report (`report.md` / `report.pdf`, in French): FPGA resource usage per component, cost of CBC mode, critical path and Fmax analysis.

## `asic-backend/`: ASIC flow study
- Synthesis, static timing analysis, and area/power extraction of the PRESENT module for several **loop-unrolling factors** (`UNROLL_FCTR`).
- Trade-off analysis between throughput, area and power. The report is `Backend_ASIC_report.pdf` (in French). Layout screenshots are in `DessinAnex/`. The GDS files were omitted because of their size.

## Context
Developed for the 4SE09 course (Introduction to SoC design) at Télécom Paris, 2025-2026. The course provided the board setup and base IPs.

Reference: A. Bogdanov et al., *PRESENT: An Ultra-Lightweight Block Cipher*, CHES 2007.
