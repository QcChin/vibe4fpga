# Integration — OpenCode

> 🌐 [中文](integration-opencode.zh.md) · **English**

## Prerequisites

* **uv** 0.4+
* **Python** 3.11 or 3.12
* **OpenCode** ([install](https://opencode.ai))
* **Open-source EDA tools**: iverilog, verilator, yosys (see
  [`integration-claude-code.md`](integration-claude-code.md#prerequisites))
* Optional: **Rust stable** to build `waveform-mcp-rs`; **Vivado / Quartus /
  nextpnr / pyvisa** for the vendor and instrument tools

No API key is needed: the MCPs make no LLM calls.

## Install the MCPs

Run the installer from the README, or `make bootstrap` from a clone, or
`uv tool install .` from each package.

## Configure OpenCode

OpenCode reads MCP config from `%APPDATA%\opencode\config.json` (Windows)
or `~/.config/opencode/config.json` (macOS/Linux). You can also scope the
config per project via `.opencode/opencode.json` at the project root.

The generator output is at
[`configs/opencode-mcp-config.yaml`](../configs/opencode-mcp-config.yaml).
Paste the `mcp:` block into your JSON config (translating YAML → JSON):

```json
{
  "mcp": {
    "datasheet-mcp":    { "type": "stdio", "command": ["datasheet-mcp"] },
    "eda-bridge-mcp":   { "type": "stdio", "command": ["eda-bridge-mcp"] },
    "fpga-project-mcp": { "type": "stdio", "command": ["fpga-project-mcp"] },
    "instrument-mcp":   { "type": "stdio", "command": ["instrument-mcp"] },
    "waveform-mcp-rs":  { "type": "stdio", "command": ["waveform-mcp-rs"] }
  }
}
```

Vendor tools not on PATH can be pointed at with an `env` object, for
example `"env": { "QUARTUS_ROOTDIR": "C:\\intelFPGA_lite\\23.1\\quartus" }`
on `eda-bridge-mcp`.

## Commands (skills)

The repo ships `.opencode/commands/` with one `command.md` per host-side
workflow. Copy the directory into your project root (or clone this repo),
and OpenCode shows each as a slash command:

```
/spec2rtl       write RTL → eda-bridge-mcp.check_rtl → run_simulation → synthesize_generic
/review         eda-bridge-mcp.check_rtl + host review of CDC / reset / spec intent
/gen-tb         write a testbench → eda-bridge-mcp.run_simulation until verdict pass
/timing         eda-bridge-mcp.get_timing_report / quartus_timing_report / pnr_ice40
/score-verify   eda-bridge-mcp.score_verification
/debug-wave     waveform-mcp-rs.detect_anomalies → extract_signal_events → map_signal_to_rtl
/analyze-diff   instrument-mcp.analyze_instrument_diff
```

Each command file lists the MCP tools it uses and the workflow steps.

## Verify

Start `opencode` and list the MCP servers; all five should be connected.
Then try:

```
/spec2rtl Write a 4-bit saturating counter with synchronous reset.
```

OpenCode's model writes the RTL, then calls `check_rtl` and
`run_simulation` and reports the tool results.

## Troubleshooting

| Symptom | Cause | Fix |
| --- | --- | --- |
| Slash command not listed | `.opencode/commands/` not in the project OpenCode is running in | clone this repo in your workspace, or copy `.opencode/commands/` into your project root |
| `mcp.fpga-project-mcp: exited immediately` | MCP crashed at startup | run the binary directly and inspect stderr; most common: missing Python deps or wrong Python version |
| `check_rtl` reports `tools_missing` | verilator or yosys not on PATH | install them (see Prerequisites) |
| Tool output garbled (Windows) | GBK console, non-UTF-8 stdout | already handled by `vibe4fpga-platform`; if it persists, `set PYTHONUTF8=1` before launching OpenCode |
