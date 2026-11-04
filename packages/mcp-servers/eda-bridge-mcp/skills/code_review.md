## Workflow

1. Call `eda-bridge-mcp.check_rtl` with the files (and `top_module` when
   known). It runs Verilator `-Wall` and Yosys `check` and returns findings
   tagged by `category`.
2. Report the tool findings first, grouped by category. These are facts: quote
   the tool, file and line.
3. Then read the RTL yourself for what the tools cannot prove, and label these
   findings as your judgement:
   - **CDC**: a signal driven in one clock domain and used in another without
     a synchronizer. Look for multiple `posedge` clocks in the module.
   - **Reset coverage**: registers missing from the reset branch.
   - **Signedness**: `signed` and unsigned operands mixed in arithmetic.
   - **Spec intent**: behaviour that compiles cleanly but does not match the
     spec.
4. If `tools_missing` is non-empty, tell the user which checks did not run.
   Do not stand in for a missing tool by guessing.

| Category | Source | Typical fix |
| --- | --- | --- |
| `latch` | Verilator LATCH, Yosys proc_dlatch | Add `else`/`default`, or assign defaults at the top of the block |
| `multi_driver` | Verilator MULTIDRIVEN, Yosys check | Drive each signal from exactly one block |
| `comb_loop` | Verilator UNOPTFLAT, Yosys check | Break the loop with a register |
| `undriven` | Verilator UNDRIVEN, Yosys check | Drive the signal or remove it |
| `blocking_nonblocking` | COMBDLY / BLKSEQ | Use `<=` in sequential blocks and `=` in combinational ones |
| `width` | WIDTH* | Size the operands explicitly |
