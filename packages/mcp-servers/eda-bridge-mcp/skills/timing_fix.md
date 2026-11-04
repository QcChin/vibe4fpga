## Workflow

1. Get the numbers from a tool, never from memory:
   - Vivado: `eda-bridge-mcp.get_timing_report` (the newest `timing*.rpt`
     under the project).
   - Quartus: `quartus_timing_report`.
   - Open-source flow: `pnr_ice40` / `pnr_ecp5` return `fmax_mhz`.
2. For each failing path, find its start and end points in the RTL with
   `fpga-project-mcp.search_signal_tool`.
3. Recommend fixes in this order of preference:
   1. **Pipeline register.** Break the path with a flip-flop. This adds one
      cycle of latency, so check every consumer of the signal.
   2. **Restructure logic.** Use one-hot state, precomputed flags or MSB
      tests in place of wide comparators. This is the best long-term fix but
      needs re-simulation.
   3. **Multicycle path** (`set_multicycle_path -setup 2` plus the matching
      `-hold 1`). Use it only when the data is provably held for 2 cycles, and
      state that reason in a comment in the constraint file.
4. After each change, re-run synthesis or P&R and compare WNS. Report the
   before and after numbers.
