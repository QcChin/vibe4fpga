## Workflow

1. Read the RTL (and its spec when one exists). If the ports are not obvious,
   get them from `fpga-project-mcp.scan_project`, which returns `ports`.
2. Write the testbench to the rules below.
3. Call `eda-bridge-mcp.run_simulation` with the testbench and the RTL
   sources.
   - If the compile fails, fix the testbench (or report the RTL bug) and
     run it again.
   - The verdict must be `pass`. `unclear` means the testbench never printed
     a PASS/FAIL marker, so fix the testbench.
4. When a test fails, dump a VCD and call `waveform-mcp-rs.detect_anomalies`
   and `extract_signal_events` around the failing time before you change any
   code.

## Testbench rules (Icarus `-g2012` compatible)

1. Self-contained: DUT instance plus clock and reset generation. Start with
   `` `timescale 1ns/1ps ``.
2. Hold reset for at least 5 cycles before applying stimulus.
3. Scenarios to cover:
   - basic function;
   - boundaries (max/min values, simultaneous events);
   - reset asserted in the middle of an operation;
   - back-to-back transactions.
4. Self-checking: compare against an expected value, count errors, and
   finish with a single line, `PASS` or `FAIL: <n> errors`. The simulation
   verdict parser reads these markers.
5. A watchdog that calls `$fatal` at 10× the expected run time.
6. `$dumpfile`/`$dumpvars` guarded by `` `ifdef DUMP ``.
7. Icarus has no covergroups and only partial SVA. Keep assertions
   procedural (`if (!cond) $error(...)`). Use concurrent SVA only inside
   `` `ifdef FORMAL ``.
