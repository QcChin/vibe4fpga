# demo_uart_rx

> **Status (v0.4.0): both testbenches pass.** This demo was produced in
> v0.3 by the old in-MCP LLM pipeline and was never simulated at the time.
> v0.4 ran it through the real toolchain, which found one RTL bug and three
> testbench bugs (below). It is now part of `make test-e2e`.

A reference run of the `fpga_flow` skill on a small but realistic design: a
UART 8-N-1 receiver at 115200 baud on a 50 MHz clock.

## What this demo shows

- How the 6-phase `fpga_flow` workflow takes a project from requirements to
  RTL, with a reviewable document per phase under `docs/fpga/`.
- Why v0.4 replaced model self-checks with tool checks. The v0.3 pipeline
  generated, reviewed and "self-checked" this RTL and testbench without ever
  running a simulator. Running them for real exposed the bugs listed
  below, none of which the model checks had flagged.

## Current results (real toolchain)

| Step | Tool | `uart_baud_gen` | `uart_rx` |
| --- | --- | --- | --- |
| Structural check | `eda-bridge-mcp.check_rtl` | 0 errors, 0 warnings | 0 errors, 3 warnings: 2 × `WIDTHTRUNC` on `MID_START` / `MID_BIT` (uart_rx.v:31-32), 1 × `MULTITOP` (both files linted together) |
| Synthesis | `synthesize_generic` / `synthesize_ice40` | succeeds | succeeds (iCE40: 50 LUT, 37 FF after the start-bit fix; 41 LUT, 36 FF before) |
| Simulation | `run_simulation` (Icarus) | **pass** (all checks) | **pass** (tests 1-6; 7-8 are observational) |

## Bugs found by running the tools

Before the fixes, `uart_baud_gen` failed 1 check and `uart_rx` failed all 6
tests.

**RTL bug: start-bit detection was level-sensitive** (`rtl/uart_rx.v`).
The spec says IDLE waits for `rx_in_sync` to *fall*. The RTL entered START
whenever the line was low. After a framing error the line is still low,
so the receiver immediately started a phantom frame. That frame consumed
the real start bit of the next byte, and the first back-to-back byte read
`0x4a` for `0xa5`. The fix adds an `rx_in_prev` register and starts only on
a 1→0 edge. Found with `waveform-mcp-rs.extract_signal_events`: `state`
went STOP→IDLE→START within the same frame-error cycle.

**Testbench bug: bit time in clocks, not ticks** (`tb/uart_rx_tb.sv`).
The DUT samples every OVERSAMPLE *ticks*, and the testbench's tick
generator fires every OVERSAMPLE clocks, so one bit is 256 clocks. The
testbench held each bit for 16 clocks, which is 1/16 of a bit. That caused
"no valid" on every clean frame. The fix adds `BIT_CLKS = OVERSAMPLE *
TICK_DIV`.

**Testbench bug: it listened after the frame ended** (`tb/uart_rx_tb.sv`).
The DUT pulses `rx_valid` at mid-stop-bit, before `send_uart_byte`
returns, and the one-cycle pulse was gone by the time `wait_for_output`
started. The new `send_and_wait` task forks sender and monitor. The
back-to-back test already did this.

**Testbench bug: off-by-one in `reset_recovery`** (`tb/uart_baud_gen_tb.sv`).
The RTL's first tick after reset comes DIV cycles later, which is the same
period as every later tick and matches the spec. The check expected DIV-1.
The RTL was right, so the expectation was fixed.

### Changes made to run them on Icarus

The generated testbenches originally did not compile on Icarus. Two
mechanical fixes were applied in v0.4:
- covergroups wrapped in `` `ifdef COVERAGE `` (Icarus has none);
- `$past(...)` in the procedural tick check replaced with explicit
  previous-cycle registers.

## Reproduce

From the repo root, with `iverilog`, `verilator` and `yosys` on PATH:

```bash
make test-e2e        # runs check → sim → synth on every example
```

Or by hand:

```bash
cd examples/demo_uart_rx
iverilog -g2012 -o /tmp/baud.vvp rtl/uart_baud_gen.v tb/uart_baud_gen_tb.sv && vvp /tmp/baud.vvp
iverilog -g2012 -o /tmp/rx.vvp rtl/uart_rx.v rtl/uart_baud_gen.v tb/uart_rx_tb.sv && vvp /tmp/rx.vvp
```

## Artifact map

```
demo_uart_rx/
├── docs/fpga/
│   ├── 01_requirements.md              ← filled from template
│   ├── 02_architecture.md              ← block diagram + clock domains
│   ├── 03_module_specs/
│   │   ├── uart_baud_gen.md            ← port table, behavior, coverage hints
│   │   └── uart_rx.md                  ← FSM with 11 states, 7 coverage points
│   ├── 04_rtl_review/
│   │   ├── uart_baud_gen.md            ← v0.3 LLM review (historical) + v0.4 check_rtl
│   │   └── uart_rx.md                  ← v0.3 LLM review (historical) + v0.4 check_rtl
│   ├── 05_verification/
│   │   └── plan.md                     ← tb files + current sim results
│   └── 06_closure/
│       └── DEFERRED.md                 ← synthesis done; P&R / bitstream pending
├── rtl/
│   ├── uart_baud_gen.v
│   └── uart_rx.v
└── tb/
    ├── uart_baud_gen_tb.sv
    └── uart_rx_tb.sv
```

## How the artifacts were produced (v0.3, historical)

| Step | How |
|------|-----|
| Phase 1-3 docs | Claude Code drove the conversation per the `fpga_flow` SKILL.md |
| `rtl/*.v` | A one-off driver script called the v0.3 RTL-generator prompt through the since-removed in-MCP LLM client |
| `04_rtl_review/*.md` | The same script called the since-removed LLM `review_rtl` tool |
| `tb/*.sv` | The since-removed LLM `generate_testbench` tool |
| Phase 5 sim / phase 6 synth | Skipped at the time: iverilog and yosys were not installed |

The driver script (`.run_spec2rtl.py`) was deleted in v0.4 because it
imported modules that no longer exist.

## Remaining work

1. Clean up the `WIDTHTRUNC` warnings on `MID_START` / `MID_BIT` (size the
   localparams explicitly).
2. Run `pnr_ice40` and `pack_ice40_bitstream` (needs nextpnr + icestorm) for
   the iCE40 target in `01_requirements.md`.
