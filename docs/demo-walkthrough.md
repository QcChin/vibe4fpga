# End-to-end demo walkthrough

> 🌐 [中文](demo-walkthrough.zh.md) · **English**

A 10-minute demo that runs the full closed loop: the host model writes the
code, and deterministic tools check it. It uses the tiny
[`saturating_counter`](../examples/saturating_counter/) DUT as a worked
example.

**Prereqs:**
* MCPs installed (installer from the README, or `make bootstrap`)
* Claude Code / Codex / OpenCode configured with the snippet from `configs/`
* `brew install icarus-verilog verilator yosys` (macOS),
  `sudo apt install iverilog verilator yosys` (Ubuntu) or OSS CAD Suite (Windows)

No API key is needed. Every step below is a prompt you type into your agent
host. The host's own model does the writing and reasoning and calls the MCP
tools to check its work.

---

## 1 · Write RTL from a spec

**Prompt:**
> Use spec2rtl to build me a 4-bit up/down saturating counter.
> It should clamp at `4'hF` when counting up and `4'h0` when counting
> down rather than wrapping. Expose `at_max` / `at_min` status flags.
> Active-low synchronous reset, 100 MHz target clock.

**What happens:**
* The `spec2rtl` skill tells the host to extract the intent, ask about
  blocking ambiguities (a saturating counter has none), and write the RTL
  following the skill's RTL rules.
* The host then calls `eda-bridge-mcp.check_rtl` on the file. It fixes any
  `error`, `latch`, `multi_driver`, `comb_loop` or `undriven` finding and
  re-checks, for up to 3 rounds.

The result should look similar to
[`examples/saturating_counter/saturating_counter.v`](../examples/saturating_counter/saturating_counter.v).

---

## 2 · Review the RTL

**Prompt:**
> Now run code_review on it.

**What happens:**
* `eda-bridge-mcp.check_rtl` runs Verilator `-Wall` and Yosys
  `proc; check`, and returns
  `{findings, error_count, warning_count, by_category, tools_missing}`.
* The host reports those tool findings first. It then adds its own
  judgement on what tools can't prove (CDC, reset coverage, signedness,
  spec intent), labelled as such.

For the reference counter, `check_rtl` reports zero errors and no
latch / multi-driver / loop findings.

---

## 3 · Write a testbench and simulate

**Prompt:**
> Write a self-checking testbench for the counter with testbench_gen. Cover
> reset recovery, saturation at both bounds, and the enable-held-low case.

**What happens:**
* The host writes the testbench following the skill's rules. The rules are
  Icarus `-g2012` compatible: procedural checks, a final `PASS` /
  `FAIL: <n> errors` line, a watchdog, and no covergroups.
* `eda-bridge-mcp.run_simulation` compiles the testbench with `iverilog
  -g2012`, runs it with `vvp`, and parses the log:
  * it counts PASS / FAIL / `$error` / `$fatal` / assertion markers;
  * it collapses the counts into a `verdict` ∈ `{pass, fail, error, unclear}`.
* The host iterates until the verdict is `pass`. `unclear` (no markers)
  counts as not done.

```json
{
  "success":  true,
  "verdict":  "pass",
  "summary":  { "pass_count": 5, "fail_count": 0, ... },
  "stdout":   "...",
  "vcd_path": null
}
```

A reference testbench is
[`examples/saturating_counter/tb_saturating_counter.sv`](../examples/saturating_counter/tb_saturating_counter.sv).

---

## 4 · If a test fails, debug the waveform

Suppose the verdict was `fail`. Ask:

> Use waveform_debug on `saturating_counter.vcd`. Focus on count and dir.

**What happens:**
* `waveform-mcp-rs.detect_anomalies` runs 5 deterministic detectors
  (glitch, X/Z, CDC, AXI, handshake timeout). It returns the findings, the
  inferred clock and a compressed event narrative.
* The host uses `extract_signal_events` around each finding and
  `map_signal_to_rtl` to find the driving code. It then explains the root
  cause from that evidence and proposes a fix.

---

## 5 · Synthesize

**Prompt:**
> Synthesize it for iCE40 and tell me the resource usage.

`eda-bridge-mcp.synthesize_ice40` runs Yosys and returns the cell counts.
For the reference counter that is 12 `SB_LUT4`, 4 `SB_DFFER` and 4
`SB_CARRY`, as `cells: {lut: 12, ff: 4, ...}`.

---

## 6 · Score the run

**Prompt:**
> Score this verification run with the verification skill.

**What happens:**
* The host passes the real lint output and the sim log to
  `eda-bridge-mcp.score_verification`. It can also pass a
  `spec_check_results` list that it built itself by reading the spec
  clause by clause.
* The scorer is deterministic:
  `{stages, score, verdict, breakdown, notes, missing_stages}`.
* Thresholds: **PASS ≥ 85**, **REVIEW 60–84**, **FAIL < 60**. A missing lint
  or sim report, or a sim log with no PASS/FAIL markers, caps the verdict at
  REVIEW.

---

## What's *not* demonstrated here

* **Vendor flows**: Vivado (`run_synthesis`) and Quartus
  (`compile_quartus_project`) need those tools installed and are not run
  in CI.
* **Place & route**: `pnr_ice40` / `pnr_ecp5` need nextpnr on PATH.
* **Oscilloscope correlation**: `instrument-mcp.analyze_instrument_diff`
  needs a CSV capture or a real scope with a `pyvisa` backend.

See [`docs/architecture.md`](architecture.md) for the full MCP inventory.

---

## Rehearse offline

Without an agent host you can run the same loop the CI e2e job runs:

```bash
make test-e2e     # check_rtl → run_simulation → synthesize_generic on examples/
```

Or run the reference testbench by hand:

```bash
cd examples/saturating_counter
iverilog -g2012 -o tb.vvp saturating_counter.v tb_saturating_counter.sv
vvp tb.vvp
```
