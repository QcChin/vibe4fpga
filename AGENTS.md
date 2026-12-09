# AGENTS.md

> Generated from `CLAUDE.md` by `tools/gen-skills/generate.py` — do not hand-edit; edit `CLAUDE.md` and run `make gen-skills`.

This file gives Codex (and other AGENTS.md-aware agents) the same repository guidance that `CLAUDE.md` gives Claude Code.

## Repository shape

MCP-first monorepo: 5 MCP servers (4 Python + 1 Rust) that give agent hosts (Claude Code / Codex CLI / OpenCode) **deterministic** tools for an FPGA workflow. No MCP calls an LLM or needs an API key: the host model does the reasoning, and the tools run real programs to prove the result.

- `fpga-project-mcp` — pyslang-based project scan (modules, ports, hierarchy, signal search, naming conventions).
- `eda-bridge-mcp` — every external EDA tool: `check_rtl` (Verilator + Yosys check), Icarus simulation, Yosys/nextpnr, Vivado, Quartus, and `score_verification`. Absorbed `yosys-mcp`, `quartus-mcp`, `vibe4fpga-verify-mcp` in v0.4.0.
- `waveform-mcp-rs` (Rust) — VCD/FST parsing, AXI4 decoding, RTL source mapping, `detect_anomalies`.
- `instrument-mcp` — oscilloscope CSV / SCPI capture, alignment, 7-category diff classifier (experimental).
- `datasheet-mcp` — Qdrant RAG over datasheets; local embeddings by default.

Host-side workflow skills (`spec2rtl`, `code_review`, `testbench_gen`, `timing_fix`, `verification`, `waveform_debug`, `instrument_analyze`) are Markdown under `packages/mcp-servers/*/skills/`, rendered by `make gen-skills`. Plus 2 shared Python libs:
- `packages/shared/platform/` — cross-platform scratch paths, tool discovery, `async run()` that forces UTF-8 in child env and applies `\\?\` long-path prefix on Windows.
- `packages/shared/mcp-testkit/` — `stdio_server_spawn("<mcp-name>")` fixture for Tier-1 smoke tests (dev-only, not published).

See `docs/architecture.md` for the full picture.

## Common commands

Always run from the repo root unless noted.

| Command | What it does |
| ------- | ------------ |
| `make install` | Install `uv` (if missing) and `uv sync --all-extras` every Python package. First-time bootstrap. |
| `make sync` | `uv sync` all Python packages (after dep changes). |
| `make test` | Run `pytest -q` in every Python package (exit 5 = no tests is accepted), then `cargo test --locked` for `waveform-mcp-rs`. Stops on first failure. |
| `make test-e2e` | Closed loop on `examples/` with real iverilog + verilator + yosys, plus fleet-wide skill cross-ref check. Needs those tools on PATH. |
| `make gen-skills` | Regenerate `.claude/skills/*/SKILL.md`, `.opencode/commands/*.md`, and `configs/*` from each MCP's `skill.yaml`. |
| `make gen-skills-check` | CI drift check — fails if any generated file is out of date. |
| `make dev-<mcp-name>` | Spawn a single MCP over stdio for ad-hoc debugging (e.g. `make dev-fpga-project-mcp`). |

Per-package operations (inside any `packages/.../<pkg>` directory):
- `uv sync --all-extras` — sync dependencies for that package.
- `uv run pytest --tb=short -q` — run that package's tests only.
- `uv run pytest tests/test_scanner.py::test_foo` — single test.
- `uv tool install .` — expose the console-script (e.g. `fpga-project-mcp`) on PATH so host configs can launch it.

Rust: `cd packages/mcp-servers/waveform-mcp-rs && cargo test --locked`.

Ruff is configured (`select = ["E", "F", "I"]`) in each `pyproject.toml` — run `uv run ruff check .` inside a package if you want the linter.

## Python version

All Python packages target **3.11–3.12** (`requires-python = ">=3.11,<3.13"`). 3.13 is not yet supported by the `mcp` SDK. CI uses 3.12 on `windows-latest`.

## Per-MCP structure (follow this shape for new MCPs)

```
packages/mcp-servers/<name>/
  pyproject.toml          path-deps on the shared libs; optional deps behind [extras]
  skill.yaml              single source of truth for gen-skills
  skills/<skill>.md       host-side workflow body (body_file in skill.yaml)
  src/<pkg>/
    server.py             FastMCP entrypoint + @mcp.tool() registrations
  tests/
    test_smoke.py                Tier 1 — handshake + list_tools
    test_skill_yaml_parity.py    asserts declared skills exist as real tools
    test_*.py                    Tier 2 — pure-logic unit tests
```

Inter-package deps are path-editable (`[tool.uv.sources]` → `{ path = "../../shared/...", editable = true }`). Adding a new MCP means repeating those entries.

**No LLM calls inside MCPs.** A tool must return facts from a program or a parser. Judgement (spec intent, root cause, fix choice) belongs in the host-side skill body, not in the server.

## skill.yaml is the source of truth

`tools/gen-skills/generate.py` reads every `packages/mcp-servers/*/skill.yaml` and writes:
- `.claude/skills/<id>/SKILL.md` (Claude Code format)
- `.opencode/commands/<name>.md` (OpenCode format)
- `configs/claude-mcp-config.json`, `configs/codex-config.toml`, `configs/opencode-mcp-config.yaml` (whole-fleet host snippets)
- `.agents/skills/**` (Codex mirror of `.claude/skills`, including hand-written `fpga_flow`) and `AGENTS.md` (derived from this file — edit `CLAUDE.md`, never `AGENTS.md`)

**Never hand-edit the generated files** — edit `skill.yaml` then run `make gen-skills`. The generator is YAML-only (no MCP imports) so it works on a fresh clone before anything is installed; per-MCP `test_skill_yaml_parity.py` is what asserts the declaration matches the real `list_tools()` output. CI runs `--check` and fails on drift; it also deletes generated files whose skill was removed (hand-written skills like `fpga_flow` carry no generator marker and are never touched).

Skill schema: `tools:` is a list of local tool names or `<mcp>.<tool>` refs to another MCP in the fleet; `body_file:` points at the Markdown workflow under `skills/`. Cross-MCP refs are checked against live tool lists by `eda-bridge-mcp/tests/test_fleet_refs.py` (run via `make test-e2e`).

## Cross-platform rules (enforced by CI)

1. **No `/tmp` hardcodes.** `grep -RIn '"/tmp' packages/mcp-servers packages/shared` must return zero hits — use `vibe4fpga_platform.scratch_file(suffix)` / `scratch_dir(prefix)` instead. The `no-tmp-hardcode` CI job fails the build otherwise.
2. **All subprocess calls go through `vibe4fpga_platform.run()`.** It forces `PYTHONIOENCODING=utf-8` + `PYTHONUTF8=1` in the child env (prevents GBK corruption on CN Windows), adds `\\?\` long-path prefix when Windows paths exceed 240 chars, and surfaces timeouts as `ProcessTimeoutError`.
3. **Tool discovery via `find_tool` / `require_tool`.** Respects `PATHEXT` on Windows and vendor install-hint env vars (`VIVADO_ROOT`, `QUARTUS_SH`, etc.). Don't hardcode executable names.
4. **Windows is a Tier-1 target.** Dev often happens on macOS but CI runs the Python + Rust matrix on `windows-latest` only (macOS runners were dropped for queue starvation); the toolchain e2e job runs on `ubuntu-latest`.

## Testing tiers

| Tier | Scope |
| ---- | ----- |
| 1. Smoke | Every MCP: stdio handshake + `list_tools` returns the expected set. |
| 2. Pure-logic unit | Parsers, scanner, detectors, scorer. Deterministic, no network, no external tools. |
| 3. Tool-conditional | `eda-bridge`, `instrument` — skipped unless the external tool is on the runner. |
| 4. Toolchain e2e | `make test-e2e`: `examples/` through check → sim → synth with real iverilog/verilator/yosys. Known-failing UART sims are `xfail(strict=True)`. |

`pytest` exit code 5 (no tests collected) is accepted by both CI and `make test`; only `mcp-testkit` relies on it. Don't let it mask test files you expected to add.

## Release

Single-tag release for the 5 published Python packages (`platform` + 4 MCPs; `mcp-testkit` is dev-only) + the Rust crate. Bump versions, `make gen-skills-check && make test`, then `git tag -a vX.Y.Z -m "..." && git push origin vX.Y.Z`. Workflow is `.github/workflows/release.yml` — uses PyPI trusted publishing via the `release` GitHub environment; no API tokens to manage. See `docs/releasing.md` for the PyPI pending-publisher setup that has to happen once per package.

Package names: the Python MCPs publish under their bare name (`fpga-project-mcp`, ...). `yosys-mcp`, `quartus-mcp` and `vibe4fpga-verify-mcp` are superseded by `eda-bridge-mcp`; `packages/deprecated/` holds their one-off 0.4.0 tombstone releases (see `docs/releasing.md`). Don't revive them as MCPs.
