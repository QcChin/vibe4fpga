# Integration — Claude Code

> 🌐 [中文](integration-claude-code.zh.md) · **English**

## Prerequisites

* **uv** 0.4+ (`curl -LsSf https://astral.sh/uv/install.sh | sh`)
* **Python** 3.11 or 3.12 (3.13 is not yet supported by the `mcp` SDK)
* **Claude Code** ([install](https://claude.com/claude-code))
* **Open-source EDA tools** that the MCPs drive:
  `brew install icarus-verilog verilator yosys` (macOS),
  `sudo apt install iverilog verilator yosys` (Debian/Ubuntu), or
  [OSS CAD Suite](https://github.com/YosysHQ/oss-cad-suite-build) (Windows)
* Optional: **Rust stable** to build `waveform-mcp-rs` from source;
  **Vivado / Quartus / nextpnr / pyvisa** for the vendor and instrument tools

No API key is needed: the MCPs make no LLM calls.

## Install the MCPs

End users: run the installer from the [README](../README.md#quick-start).

From a clone:

```bash
make install     # uv sync each package
make bootstrap   # uv tool install . per package + cargo install + host merge
```

Or per-MCP, from inside each package:

```bash
cd packages/mcp-servers/fpga-project-mcp
uv sync --all-extras
uv tool install .   # exposes `fpga-project-mcp` on your PATH
```

Repeat for `eda-bridge-mcp`, `instrument-mcp` and `datasheet-mcp`, and run
`cargo install --path packages/mcp-servers/waveform-mcp-rs` for the Rust MCP.

## Configure `~/.claude.json`

The generator ships a ready-to-paste snippet at
[`configs/claude-mcp-config.json`](../configs/claude-mcp-config.json).
Merge its `mcpServers` object into your host config:

```json
{
  "mcpServers": {
    "datasheet-mcp":    { "command": "datasheet-mcp" },
    "eda-bridge-mcp":   { "command": "eda-bridge-mcp" },
    "fpga-project-mcp": { "command": "fpga-project-mcp" },
    "instrument-mcp":   { "command": "instrument-mcp" },
    "waveform-mcp-rs":  { "command": "waveform-mcp-rs" }
  }
}
```

Vendor tools that are not on PATH can be pointed at with an `env` block, for
example `"env": { "VIVADO_ROOT": "C:\\Xilinx\\Vivado\\2024.2" }` on
`eda-bridge-mcp`. The full list of optional variables is in each MCP's
`skill.yaml` and in the generated SKILL.md files.

On Windows the file lives at `%USERPROFILE%\.claude.json`; on macOS at
`~/.claude.json`.

Upgrading from v0.3: delete the old `quartus-mcp`, `yosys-mcp` and
`verify-mcp` entries (merged into `eda-bridge-mcp`) and any
`ANTHROPIC_*` / `VIBE4FPGA_LLM` env blocks.

## Skills

The repo ships `.claude/skills/` with one SKILL.md per host-side workflow.
Each skill tells Claude which deterministic tools to call and what result
counts as done. Claude Code auto-discovers them when the directory is in a
project it can see (clone this repo or copy `.claude/skills/` into your
project).

| Skill | Main tools | Intent trigger |
| --- | --- | --- |
| `spec2rtl` | `eda-bridge-mcp.check_rtl`, `run_simulation`, `synthesize_generic` | "spec", "rtl", "verilog from english" |
| `code_review` | `eda-bridge-mcp.check_rtl`, `run_lint` | "review", "lint", "cdc", "latch" |
| `testbench_gen` | `eda-bridge-mcp.run_simulation`, `waveform-mcp-rs.detect_anomalies` | "testbench", "tb", "simulate" |
| `timing_fix` | `eda-bridge-mcp.get_timing_report`, `quartus_timing_report`, `pnr_ice40` | "timing", "slack", "wns", "fmax" |
| `verification` | `eda-bridge-mcp.score_verification` | "verify", "sign-off", "coverage" |
| `waveform_debug` | `waveform-mcp-rs.detect_anomalies`, `extract_signal_events` | "waveform", "vcd", "glitch", "stall" |
| `instrument_analyze` | `instrument-mcp.analyze_instrument_diff` | "oscilloscope", "scope", "measured vs sim" |
| `fpga_flow` (hand-written) | dispatches to the skills above | FPGA / HDL design intent |

## Verify

Restart Claude Code, open a chat, and run `/mcp`. All five servers should
show as connected.

Then try a prompt matching one of the skill triggers:

> Write an RTL module for a 4-bit saturating counter with asynchronous reset. Use spec2rtl.

Claude writes the Verilog itself, then calls `eda-bridge-mcp.check_rtl`,
writes a testbench and calls `run_simulation`. It reports the module as done
only when the check is clean and the simulation verdict is `pass`.

## Troubleshooting

| Symptom | Cause | Fix |
| --- | --- | --- |
| A server fails to start | MCP not on PATH | `uv tool install .` from that package's dir (or `cargo install --path .` for the Rust MCP), then restart Claude Code |
| `check_rtl` returns `tools_missing: ["verilator"]` or `["yosys"]` | EDA tool not installed / not on PATH | install it (see Prerequisites) or set `YOSYS_PATH` |
| `run_simulation` returns `iverilog not found in PATH` | Icarus not installed | install `icarus-verilog` / `iverilog` |
| Tool returns `ToolNotFoundError: vivado` | Vivado not on PATH and `VIVADO_ROOT` unset | set `VIVADO_ROOT` in the `env` block or add the Vivado `bin/` dir to PATH |
| Garbled Chinese characters in tool output | CN Windows GBK console | already handled by `vibe4fpga-platform`; see [`windows-setup.md`](windows-setup.md) if the issue persists |
| Skills don't appear in the slash menu | `.claude/skills/` not in the project Claude Code is working on | clone this repo into your workspace or copy `.claude/skills/` to your project root |
