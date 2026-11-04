# vibe4fpga

> 🌐 [中文](README.zh.md) · **English**

Five [Model Context Protocol](https://modelcontextprotocol.io) servers that
give **Claude Code**, **Codex CLI** and **OpenCode** deterministic FPGA tools:
project scanning, RTL checks, simulation, synthesis / place & route, waveform
anomaly detection, oscilloscope comparison and datasheet search.

The MCPs make no LLM calls and need no API key. Your agent host writes and
reasons about the RTL; the tools run real programs (Verilator, Yosys, Icarus,
nextpnr, Vivado, Quartus) and report what actually happened.

Runs on **Windows**; developed on **macOS**.

## Quick start

### End user — no clone needed

```bash
# macOS / Linux
curl -fsSL https://github.com/QcChin/vibe4fpga/releases/latest/download/install.sh | sh

# Windows (PowerShell)
irm https://github.com/QcChin/vibe4fpga/releases/latest/download/install.ps1 | iex
```

The installer auto-installs `uv` if missing, pulls the 4 Python MCPs from
PyPI, downloads the Rust `waveform-mcp-rs` binary from this repo's GitHub
Release (no Rust toolchain needed), then merges MCP entries into any
detected agent host (Claude Code / Codex CLI / OpenCode). Pin a specific
release with `VIBE4FPGA_VERSION=v0.4.0` in front of the curl.

Install the open-source EDA tools the MCPs drive:

```bash
brew install icarus-verilog verilator yosys      # macOS
sudo apt install iverilog verilator yosys        # Debian / Ubuntu
# Windows: OSS CAD Suite — https://github.com/YosysHQ/oss-cad-suite-build
```

Upgrading from v0.3: `yosys-mcp`, `quartus-mcp` and `vibe4fpga-verify-mcp`
were merged into `eda-bridge-mcp`. Run `uv tool uninstall yosys-mcp
quartus-mcp vibe4fpga-verify-mcp` and remove their host-config entries.

### Contributor / from source

```bash
git clone https://github.com/QcChin/vibe4fpga.git && cd vibe4fpga
make install         # uv sync each package (no PATH exposure, no host wiring)
make bootstrap       # uv tool install . per package + cargo install + host merge
```

`make install` is the minimal contributor path. `make bootstrap` is the
developer equivalent of the end-user `install.sh` but using local sources.

## What you get

### Five MCP servers

| MCP | Tools | Highlights |
| --- | ----- | --- |
| **fpga-project-mcp** | 6 | pyslang-based scan: modules, ports, hierarchy, signal search, naming conventions |
| **eda-bridge-mcp** | 23 | `check_rtl` (Verilator + Yosys) · Icarus simulation · Yosys / nextpnr · deterministic `score_verification` · Vivado and Quartus (experimental) |
| **waveform-mcp-rs** | 7 | Rust VCD/FST parser · AXI4 decoder · RTL source mapping · `detect_anomalies` (glitch, X/Z, CDC, AXI, handshake) |
| **instrument-mcp** | 8 | CSV / SCPI capture · FFT · sim-vs-measurement alignment and 7-category diff classifier (experimental) |
| **datasheet-mcp** | 6 | LlamaIndex + Qdrant search over datasheets / IP docs; local embeddings by default |

### Host-side skills

`spec2rtl`, `code_review`, `testbench_gen`, `timing_fix`, `verification`,
`waveform_debug` and `instrument_analyze` are workflows for the host model,
not MCP tools. Each one tells the host which tools to call and when a result
counts as done, for example "`check_rtl` clean and simulation verdict
`pass`". The skill text lives in `packages/mcp-servers/*/skills/*.md`, is
declared in each `skill.yaml`, and is rendered as Claude Code skills,
OpenCode commands and Codex aliases by [`tools/gen-skills/`](tools/gen-skills/).

### Shared libraries

* [`vibe4fpga-platform`](packages/shared/platform/) — cross-platform
  scratch paths (no `/tmp` breakage on Windows), tool discovery with
  PATHEXT + env-var overrides, async `run()` that forces UTF-8 on CN Windows.
* `vibe4fpga-mcp-testkit` — dev-only stdio fixture for smoke tests.

## Layout

```
packages/
  shared/                      vibe4fpga-{platform, mcp-testkit}
  mcp-servers/
    fpga-project-mcp/          project scan (pyslang)
    eda-bridge-mcp/            checks · sim · Yosys/nextpnr · Vivado · Quartus · scoring
      skills/                  spec2rtl · code_review · testbench_gen · timing_fix · verification
    waveform-mcp-rs/           VCD/FST · AXI4 · RTL mapping · anomaly detectors (Rust)
    instrument-mcp/            scope capture + sim/real diff
    datasheet-mcp/             PDF search (embeddings, not chat)
tools/gen-skills/              generator: skill.yaml → host configs
configs/                       committed host-config snippets (auto-generated)
.claude/skills/                committed per-skill SKILL.md files
.opencode/commands/            committed per-skill command.md files
examples/                      saturating_counter, demo_uart_rx (e2e regression inputs)
docs/                          architecture, integration, setup guides
```

## Deeper reading

* [`docs/architecture.md`](docs/architecture.md) — MCP-first design decisions
* [`docs/integration-claude-code.md`](docs/integration-claude-code.md) — configure Claude Code
* [`docs/integration-codex.md`](docs/integration-codex.md) — configure Codex CLI
* [`docs/integration-opencode.md`](docs/integration-opencode.md) — configure OpenCode
* [`docs/windows-setup.md`](docs/windows-setup.md) — Vivado PATH, VISA drivers, long paths, UTF-8
* [`docs/mac-dev-setup.md`](docs/mac-dev-setup.md) — develop on Mac for a Windows target

## Status

- 5 MCP servers at **v0.4.0** (Python 3.11 – 3.12, Rust stable)
- Mac + Win CI matrix across 6 Python packages + 1 Rust crate
- `toolchain-e2e` CI job (Ubuntu, apt-installed iverilog / verilator / yosys)
  runs `make test-e2e`: `check_rtl` → `run_simulation` → `synthesize_generic`
  on every example. All examples pass. Running `demo_uart_rx` for the
  first time found one RTL bug and three testbench bugs, now fixed (see
  [`examples/demo_uart_rx/README.md`](examples/demo_uart_rx/README.md)).
- Drift gate: `tools/gen-skills/generate.py --check` fails the build when
  host adapters are out of sync with `skill.yaml`
- Hardcoded-path gate: `rg '"/tmp' packages/` must return zero hits
- Vivado and Quartus paths are only exercised when those tools are installed

## License

MIT.
