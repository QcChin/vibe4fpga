# Integration — Codex CLI

> 🌐 [中文](integration-codex.zh.md) · **English**

## Prerequisites

* **uv** 0.4+
* **Python** 3.11 or 3.12
* **Codex CLI** (`npm install -g @openai/codex` or similar; check the official docs)
* **Open-source EDA tools**: iverilog, verilator, yosys (see
  [`integration-claude-code.md`](integration-claude-code.md#prerequisites))
* Optional: **Rust stable** to build `waveform-mcp-rs`; **Vivado / Quartus /
  nextpnr / pyvisa** for the vendor and instrument tools

No API key is needed: the MCPs make no LLM calls.

## Install the MCPs

Same as Claude Code: run the installer from the README, or `make bootstrap`
from a clone, or `uv tool install .` from each package directory.

## Configure `~/.codex/config.toml`

The generator writes a ready-to-paste snippet to
[`configs/codex-config.toml`](../configs/codex-config.toml). Append it to
your Codex config (Windows path: `%USERPROFILE%\.codex\config.toml`):

```toml
[mcp_servers.datasheet-mcp]
command = "datasheet-mcp"
# Optional env vars: VIBE4FPGA_EMBED, OPENAI_API_KEY, VIBE4FPGA_DATASHEET_DB_PATH

[mcp_servers.eda-bridge-mcp]
command = "eda-bridge-mcp"
# Optional env vars: YOSYS_PATH, NEXTPNR_ICE40_PATH, NEXTPNR_ECP5_PATH, ICEPACK_PATH, VIVADO_ROOT, VIVADO_PATH, QUARTUS_SH, QUARTUS_ROOTDIR

[mcp_servers.fpga-project-mcp]
command = "fpga-project-mcp"

[mcp_servers.instrument-mcp]
command = "instrument-mcp"

[mcp_servers.waveform-mcp-rs]
command = "waveform-mcp-rs"
```

To point at a vendor tool that is not on PATH, add an inline env table:

```toml
[mcp_servers.eda-bridge-mcp]
command = "eda-bridge-mcp"
env = { VIVADO_ROOT = "C:\\Xilinx\\Vivado\\2024.2" }
```

`OPENAI_API_KEY` is only read by `datasheet-mcp`, and only when you opt in
to OpenAI embeddings with `VIBE4FPGA_EMBED=openai`.

## Skills

`make gen-skills` writes two Codex-facing files from the same sources as the
Claude Code skills:

* `AGENTS.md` at the repo root, derived from `CLAUDE.md` (repository
  guidance for agents working on vibe4fpga itself).
* `.agents/skills/<id>/SKILL.md`, a verbatim mirror of `.claude/skills`,
  including the hand-written `fpga_flow` phases.

Each MCP tool's `description` (from `list_tools`) also says what the tool
checks and what it returns. To use a workflow in your own RTL project,
reference the matching `.agents/skills/<id>/SKILL.md` from your project's
`AGENTS.md` or from the prompt.

The `codex_alias` field in each `skill.yaml` (for example `s2r` for
`spec2rtl`) is a shorthand you can mention in prompts.

## Verify

List the configured MCP servers with your Codex version's MCP listing
command; all five should be connected. Then:

```bash
codex "scan the project in ./rtl and list modules with their ports"
```

Codex should call `fpga-project-mcp.scan_project`.

## Troubleshooting

| Symptom | Cause | Fix |
| --- | --- | --- |
| `command not found: fpga-project-mcp` | entry point not on PATH | `uv tool install .` from the MCP package; confirm `~/.local/bin` (mac) or `%USERPROFILE%\.local\bin` (win) is on PATH |
| `mcp_server ...: transport closed` | MCP crashed on startup | run the binary by hand and read stderr; most common cause is a wrong Python version or missing deps |
| Codex doesn't surface a tool | tool not in `list_tools` | confirm `skill.yaml` and the `@mcp.tool()` registration are in sync (the `skill_yaml_parity` test catches this) |
| `ProcessTimeoutError` on a Vivado / Quartus / Yosys call | external tool is slow or missing | check the MCP's README Environment section; overrides include `VIVADO_ROOT`, `QUARTUS_SH`, `YOSYS_PATH` |
