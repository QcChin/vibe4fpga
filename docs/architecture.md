# Architecture

> 🌐 [中文](architecture.zh.md) · **English**

vibe4fpga is an **MCP-first** monorepo. Each capability lives behind a stdio
MCP server. The agent host (Claude Code / Codex / OpenCode) handles
orchestration: planning, tool selection, multi-turn conversation and retry
loops.

Since v0.4.0 the split of responsibilities is strict:

* **MCP tools are deterministic.** They run a real program (Verilator,
  Yosys, Icarus, nextpnr, Vivado, Quartus) or a parser and return
  structured facts. No MCP calls an LLM, and none needs an API key.
* **Judgement lives in the host.** Writing RTL, reading a spec, explaining a
  root cause and choosing a fix are done by the host model, guided by
  host-side skills (Markdown workflows) that say which tools to call and
  what counts as done.

```
┌──────────────────────────┐    ┌─────────────────────┐    ┌─────────────────────┐
│       Claude Code        │    │      Codex CLI      │    │      OpenCode       │
│  skills + MCP config     │    │ ~/.codex/config.toml│    │ commands + config   │
└────────────┬─────────────┘    └──────────┬──────────┘    └──────────┬──────────┘
             │                             │                          │
             └──────── stdio JSON-RPC ─────┴──────────── stdio JSON-RPC┘
                                 │
   ┌──────────────┬──────────────┼──────────────┬─────────────────┐
   ▼              ▼              ▼              ▼                 ▼
fpga-project   eda-bridge     waveform-mcp-rs  instrument      datasheet
  6 tools       23 tools        7 tools         8 tools         6 tools
  pyslang      verilator      VCD/FST, AXI4    CSV/SCPI,       Qdrant
  scan         yosys, iverilog anomaly          align,          search
               nextpnr, vivado detectors        classify
               quartus, score
   │              │                             │                 │
   └──────────────┴─────── vibe4fpga-platform ──┴─────────────────┘
                     scratch paths · find_tool · run() (UTF-8, \\?\)
```

## Why MCP-first

The pivot replaced a `VSCode extension → LLM Router → Skill Engine → MCP`
stack with plain MCPs. The reasons:

* **Every host already runs an agent loop.** Claude Code / Codex / OpenCode
  each have a built-in planner, executor and evaluator.
* **One backend, three hosts.** MCP is the intersection: users pick any host.
* **No router process to babysit.**

v0.4.0 took the same reasoning one step further. Earlier versions still
called an LLM inside some tools (`spec2rtl`, `code_review`, `timing_fix`,
waveform debug, testbench generation, verification report). That meant a
second model behind the host model, a second API key, double latency and
cost, and "checks" where one model graded another's output. Those tools were
removed. The parts that were deterministic (parsers, detectors, the scorer)
became plain tools, and the prompts became host-side skill bodies that end in
a tool-verified result.

## MCP servers

| MCP | Role |
| --- | --- |
| `fpga-project-mcp` | pyslang syntax-tree scan: modules, ports, instantiation hierarchy, signal search, naming conventions. No elaboration (parameters are not evaluated). |
| `eda-bridge-mcp` | Every external EDA tool. `check_rtl` (Verilator `-Wall` + Yosys `proc; check`), `run_lint`, `run_simulation` (Icarus), Yosys synthesis / formal prep, nextpnr P&R, icepack, Vivado batch, Quartus, and `score_verification`. Absorbed `yosys-mcp`, `quartus-mcp` and `vibe4fpga-verify-mcp` in v0.4.0. |
| `waveform-mcp-rs` | Rust VCD/FST parsing, event extraction, stats, AXI4 decoding, signal → RTL mapping, and `detect_anomalies` (glitch, X/Z, CDC, AXI, handshake detectors). |
| `instrument-mcp` | Oscilloscope CSV readers, SCPI capture (pyvisa), FFT, sim-vs-measurement alignment and a 7-category diff classifier. Takes simulation data as arrays; VCD parsing is waveform-mcp-rs's job. Experimental. |
| `datasheet-mcp` | LlamaIndex + Qdrant search over datasheets and IP docs. Local embeddings by default; `VIBE4FPGA_EMBED=openai` with the `[openai]` extra switches to OpenAI embeddings. |

## Host-side skills

Skill bodies live next to the MCP they mostly use:

* `packages/mcp-servers/eda-bridge-mcp/skills/`: `spec2rtl`, `code_review`,
  `testbench_gen`, `timing_fix`, `verification`
* `packages/mcp-servers/waveform-mcp-rs/skills/`: `waveform_debug`
* `packages/mcp-servers/instrument-mcp/skills/`: `instrument_analyze`

Each workflow ends in a tool check. `spec2rtl`, for example, is done only
when `check_rtl` reports no errors and no latch, multi-driver, loop or
undriven findings, `run_simulation` returns verdict `pass`, and synthesis
succeeds. The hand-written `fpga_flow` skill under `.claude/skills/` drives
the full 6-phase project workflow and dispatches to these skills.

## Shared libraries

### `vibe4fpga-platform`

Cross-platform primitives for the most common Mac↔Windows rough edges:

* `scratch_file(".vvp")` / `scratch_dir(prefix="")` replace every hardcoded
  `/tmp/...` and every ad-hoc `tempfile.TemporaryDirectory()`.
* `find_tool(name, env_var="...", extra_paths=[...])` handles Windows
  `PATHEXT` and vendor install hints (`VIVADO_ROOT`, `QUARTUS_SH`, etc.).
* `async run(cmd, timeout=...)` forces `PYTHONIOENCODING=utf-8` and
  `PYTHONUTF8=1` in the child env, adds the `\\?\` prefix on Windows paths
  over 240 chars, and surfaces timeouts as `ProcessTimeoutError`.

### `vibe4fpga-mcp-testkit`

Dev-only: the one-line fixture `stdio_server_spawn("<mcp-name>")` for Tier 1
smoke tests. Not published.

## Per-MCP structure

```
packages/mcp-servers/<name>/
  pyproject.toml             path-deps on the shared libs; optional deps behind extras
  skill.yaml                 single source of truth consumed by gen-skills
  skills/<skill>.md          host-side workflow body (body_file in skill.yaml)
  src/<pkg>/
    server.py                FastMCP entrypoint + @mcp.tool() registrations
  tests/
    test_smoke.py            Tier 1: handshake + list_tools
    test_skill_yaml_parity.py  declared local tools exist as real tools
    test_*.py                Tier 2: pure-logic unit tests
  README.md
```

## Host-adapter generation

`tools/gen-skills/generate.py` reads every `skill.yaml` and produces:

* `.claude/skills/<id>/SKILL.md`: per-skill Claude Code skill files
* `.opencode/commands/<name>.md`: per-skill OpenCode command files
* `configs/{claude-mcp-config.json, codex-config.toml, opencode-mcp-config.yaml}`:
  whole-fleet host-config snippets

A skill's `tools:` list holds local tool names or `<mcp>.<tool>` refs to
another MCP in the fleet; `body_file:` points at the Markdown workflow. The
generator is YAML-only. It checks that referenced MCPs exist and deletes
generated files whose skill was removed (hand-written skills have no
generator marker and are never touched). Live tool existence is checked by
each MCP's parity test and, for cross-MCP refs, by
`eda-bridge-mcp/tests/test_fleet_refs.py`.

All outputs are committed. CI runs `--check` and fails the build on drift.

## Testing strategy

| Tier | Who runs it | What it asserts |
| --- | --- | --- |
| 1. Smoke | every MCP, on both OSes | stdio handshake succeeds; `list_tools` returns the expected set |
| 2. Pure-logic unit | parsers, scanner, detectors, scorer | deterministic inputs give deterministic outputs; no network, no external tools |
| 3. Tool-conditional | `eda-bridge-mcp`, `instrument-mcp` | run only when the external tool (`yosys`, `verilator`, `iverilog`, `vivado`, `quartus_sh`, a `pyvisa` backend) is present |
| 4. Toolchain e2e | `make test-e2e`, CI job `toolchain-e2e` (Ubuntu) | every example goes through `check_rtl` → `run_simulation` → `synthesize_generic` with real iverilog / verilator / yosys; cross-MCP skill refs resolve to live tools |

A known-failing example simulation can be listed in `KNOWN_SIM_FAILURES` in
`test_examples_e2e.py`. It is then marked `xfail(strict=True)`, so the suite
flags the day it starts passing. The list is empty in v0.4.

CI matrix: `macos-latest` × `windows-latest` × (6 Python packages + 1 Rust
crate), plus the Ubuntu toolchain e2e job.

## Risk register

* **R7**: `/tmp` hardcoded paths break Windows. Mitigation: `platform.scratch_file`
  plus the `rg '"/tmp' packages/` grep gate in CI.
* **R5**: CN Windows GBK console corrupts subprocess stdout. Mitigation:
  `platform.run` forces UTF-8 in the child env.
* **R1**: Windows 260-char path limit. Mitigation: `platform.long_path`
  applies the `\\?\` prefix automatically when needed.
* **Vendor flows untested in CI**: Vivado and Quartus are not on the CI
  runners, so those parsers are covered only by fixture-based unit tests.
  Treat those tools as experimental.

## Rollback

The `pre-pivot-archive` tag preserves the pre-pivot tree (VSCode extension,
LLM router, collab-server, skills monolith). The in-MCP LLM tools removed in
v0.4.0 are in git history before the `refactor/deterministic-mcp` branch.
