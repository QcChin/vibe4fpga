# CLAUDE.md

> 🌐 **中文** · [English](CLAUDE.md)

本文件为 Claude Code（claude.ai/code）在本仓库工作时提供向导。

## 仓库形态

MCP-first 单一仓库：5 个 MCP 服务（4 Python + 1 Rust），给 agent 宿主（Claude Code / Codex CLI / OpenCode）提供 FPGA 工作流用的**确定性**工具。MCP 内部不调用 LLM，也不需要 API key：推理由宿主模型完成，工具负责跑真实程序来验证结果。

- `fpga-project-mcp` —— 基于 pyslang 的项目扫描（模块、端口、层次、信号搜索、命名规范）。
- `eda-bridge-mcp` —— 所有外部 EDA 工具：`check_rtl`（Verilator + Yosys check）、Icarus 仿真、Yosys/nextpnr、Vivado、Quartus，以及 `score_verification`。v0.4.0 合并了 `yosys-mcp`、`quartus-mcp`、`vibe4fpga-verify-mcp`。
- `waveform-mcp-rs`（Rust）—— VCD/FST 解析、AXI4 解码、RTL 源映射、`detect_anomalies`。
- `instrument-mcp` —— 示波器 CSV / SCPI 采集、对齐、7 类差异分类器（实验性）。
- `datasheet-mcp` —— 基于 Qdrant 的 datasheet RAG，默认使用本地 embedding。

宿主侧工作流 skill（`spec2rtl`、`code_review`、`testbench_gen`、`timing_fix`、`verification`、`waveform_debug`、`instrument_analyze`）是 `packages/mcp-servers/*/skills/` 下的 Markdown，由 `make gen-skills` 渲染。另外还有 2 个共享 Python 库：

- `packages/shared/platform/` —— 跨平台 scratch 路径、tool 发现、`async run()`（强制给子进程注入 UTF-8 环境，Windows 上对超长路径加 `\\?\` 前缀）。
- `packages/shared/mcp-testkit/` —— `stdio_server_spawn("<mcp-name>")` 这个夹具用于 Tier-1 smoke 测试（dev-only，不发布）。

完整画面见 `docs/architecture.md`。

## 常用命令

未注明时一律在仓库根目录跑。

| 命令 | 做什么 |
| ---- | ------ |
| `make install` | 没装 `uv` 就装；对每个 Python 包跑一次 `uv sync --all-extras`。首次接入用。 |
| `make sync` | 改了依赖后对所有 Python 包跑 `uv sync`。 |
| `make test` | 每个 Python 包跑 `pytest -q`（退出码 5，即没有测试，视为通过），再对 `waveform-mcp-rs` 跑 `cargo test --locked`。任一失败立刻停。 |
| `make test-e2e` | 用真实的 iverilog + verilator + yosys 对 `examples/` 跑闭环，并检查整个 fleet 的 skill 跨 MCP 引用。需要这些工具在 PATH 上。 |
| `make gen-skills` | 根据每个 MCP 的 `skill.yaml` 重新生成 `.claude/skills/*/SKILL.md`、`.opencode/commands/*.md`、`configs/*`。 |
| `make gen-skills-check` | CI 漂移检查——任意生成产物过时即失败。 |
| `make dev-<mcp-name>` | 通过 stdio 启一个 MCP（debug 用，比如 `make dev-fpga-project-mcp`）。 |

每个包内（在 `packages/.../<pkg>` 目录下）能做的事：
- `uv sync --all-extras` —— 同步该包依赖。
- `uv run pytest --tb=short -q` —— 只跑该包的测试。
- `uv run pytest tests/test_scanner.py::test_foo` —— 跑单测。
- `uv tool install .` —— 把 console-script（比如 `fpga-project-mcp`）注入 PATH，宿主配置就能 spawn 它了。

Rust：`cd packages/mcp-servers/waveform-mcp-rs && cargo test --locked`。

每个 `pyproject.toml` 都配了 Ruff（`select = ["E", "F", "I"]`），想 lint 在包目录里跑 `uv run ruff check .`。

## Python 版本

所有 Python 包瞄准 **3.11–3.12**（`requires-python = ">=3.11,<3.13"`）。`mcp` SDK 还不支持 3.13。CI 在 `windows-latest` 上用 3.12。

## 单个 MCP 的结构（新增 MCP 照这个抄）

```
packages/mcp-servers/<name>/
  pyproject.toml          对共享库走 path-deps；可选依赖走 [extras]
  skill.yaml              gen-skills 唯一的真相源
  skills/<skill>.md       宿主侧工作流正文（skill.yaml 里的 body_file）
  src/<pkg>/
    server.py             FastMCP 入口 + @mcp.tool() 注册
  tests/
    test_smoke.py                Tier 1 —— 握手 + list_tools
    test_skill_yaml_parity.py    声明的 skill 必须对应真实工具
    test_*.py                    Tier 2 —— 纯逻辑单测
```

包间依赖是 path-editable（`[tool.uv.sources]` → `{ path = "../../shared/...", editable = true }`）。新增 MCP 就把这几行抄过去。

**MCP 内部不调用 LLM。** 工具只返回程序或解析器得出的事实。判断类工作（spec 意图、根因、修复方案选择）写在宿主侧 skill 正文里，不放进 server。

## skill.yaml 是真相源

`tools/gen-skills/generate.py` 读每个 `packages/mcp-servers/*/skill.yaml`，写出：
- `.claude/skills/<id>/SKILL.md`（Claude Code 格式）
- `.opencode/commands/<name>.md`（OpenCode 格式）
- `configs/claude-mcp-config.json`、`configs/codex-config.toml`、`configs/opencode-mcp-config.yaml`（整队伍的宿主片段）
- `.agents/skills/**`（`.claude/skills` 的 Codex 镜像，包括手写的 `fpga_flow`）和 `AGENTS.md`（由英文 `CLAUDE.md` 派生；改 `CLAUDE.md`，不要改 `AGENTS.md`）

**永远不要手改生成出来的文件** —— 改 `skill.yaml` 然后 `make gen-skills`。生成器只看 YAML（不 import MCP），所以刚拉下仓库还没装东西也能跑；每个 MCP 自己的 `test_skill_yaml_parity.py` 负责断言声明 vs `list_tools()` 实际产出。CI 跑 `--check`，漂移就失败；对应 skill 被删掉的生成文件也会被清理（`fpga_flow` 这类手写 skill 没有生成器标记，不会被动）。

Skill 格式：`tools:` 是本 MCP 的工具名列表，或 `<mcp>.<tool>` 形式的跨 MCP 引用；`body_file:` 指向 `skills/` 下的 Markdown 工作流。跨 MCP 引用由 `eda-bridge-mcp/tests/test_fleet_refs.py` 对照实际工具列表检查（通过 `make test-e2e` 运行）。

## 跨平台规则（CI 强制）

1. **不允许 `/tmp` 硬编码。** `grep -RIn '"/tmp' packages/mcp-servers packages/shared` 必须零命中——用 `vibe4fpga_platform.scratch_file(suffix)` / `scratch_dir(prefix)`。`no-tmp-hardcode` CI job 否则会让构建失败。
2. **所有 subprocess 调用都走 `vibe4fpga_platform.run()`。** 它给子进程注入 `PYTHONIOENCODING=utf-8` + `PYTHONUTF8=1`（防止中文 Windows 上 GBK 乱码），Windows 路径超过 240 字符时加 `\\?\` 前缀，超时统一升级成 `ProcessTimeoutError`。
3. **Tool 发现走 `find_tool` / `require_tool`。** Windows 上认 `PATHEXT`，认厂商安装变量（`VIVADO_ROOT`、`QUARTUS_SH` 等）。可执行文件名别硬编码。
4. **Windows 是 Tier-1 目标。** 开发常在 macOS，但 CI 的 Python + Rust 矩阵只跑 `windows-latest`（macOS runner 排队拿不到，已移除）；工具链 e2e job 跑在 `ubuntu-latest` 上。

## 测试分层

| 层 | 范围 |
| -- | ---- |
| 1. Smoke | 每个 MCP：stdio 握手 + `list_tools` 返回预期集合。 |
| 2. 纯逻辑单测 | 解析器、scanner、检测器、打分器。确定性，不走网络，不调外部工具。 |
| 3. 工具条件 | `eda-bridge`、`instrument` —— 外部工具不在 runner 上就 skip。 |
| 4. 工具链 e2e | `make test-e2e`：`examples/` 用真实 iverilog/verilator/yosys 跑 check → sim → synth。已知失败的 UART 仿真标为 `xfail(strict=True)`。 |

`pytest` 退出码 5（没收集到测试）CI 和 `make test` 都接受，目前只有 `mcp-testkit` 依赖这一点。别让它掩盖你本该加的测试文件。

## 发布

整队伍单 tag 发布：5 个已发布的 Python 包（`platform` + 4 个 MCP；`mcp-testkit` 是 dev-only） + Rust crate 一起放出去。改完版本号，`make gen-skills-check && make test`，然后 `git tag -a vX.Y.Z -m "..." && git push origin vX.Y.Z`。流程文件 `.github/workflows/release.yml` —— 走 PyPI trusted publishing，通过 GitHub `release` 环境授权；不用维护 API token。每个新包首次发布前在 PyPI 注册 pending publisher 的步骤见 `docs/releasing.md`。

包名：Python MCP 用裸名发布（`fpga-project-mcp`、…）。`yosys-mcp`、`quartus-mcp`、`vibe4fpga-verify-mcp` 已由 `eda-bridge-mcp` 取代；`packages/deprecated/` 里是它们一次性的 0.4.0 墓碑版本（见 `docs/releasing.md`）。不要把它们恢复成 MCP。
