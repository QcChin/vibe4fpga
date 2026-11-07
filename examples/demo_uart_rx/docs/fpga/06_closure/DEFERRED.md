# Phase 6 — DEFERRED

Phase 6 (timing closure / bring-up) is not complete for this demo.

## Status (v0.4)

- **Synthesis runs.** `eda-bridge-mcp.synthesize_generic` and
  `synthesize_ice40` both succeed. iCE40 mapping of `uart_rx` (with
  `uart_baud_gen`) uses 50 `SB_LUT4` and 37 flip-flops (41 and 36 before the v0.4 start-bit fix added edge detection).
- **P&R and bitstream not run.** These need nextpnr-ice40 and icepack,
  which are not part of the CI toolchain.
- **Phase 5 passes** (see `../05_verification/plan.md`), so closure is no
  longer blocked on simulation.

## What unblocks Phase 6

1. Install nextpnr + icestorm (OSS CAD Suite, or `brew install nextpnr icestorm`).
2. Run, via `eda-bridge-mcp`:

```text
synthesize_ice40      → netlist JSON
pnr_ice40             → .asc + Fmax
pack_ice40_bitstream  → .bin
```

(In v0.3 these tools lived in the separate `yosys-mcp`, which has since been
merged into `eda-bridge-mcp`.)
