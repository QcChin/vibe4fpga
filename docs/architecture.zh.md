# 架构

> 🌐 **中文** · [English](architecture.md)

vibe4fpga 是一个 **MCP-first** 的单一仓库：每个能力都放在一个 stdio MCP 服务
后面，编排（规划、工具选择、多轮对话、重试）由 agent 宿主（Claude Code /
Codex / OpenCode）负责。

从 v0.4.0 起，职责划分是严格的：

* **MCP 工具是确定性的。** 每个工具运行一个真实程序（Verilator、Yosys、
  Icarus、nextpnr、Vivado、Quartus）或一个解析器，返回结构化的事实。所有
  MCP 都不调用 LLM，也不需要 API key。
* **判断交给宿主。** 写 RTL、读 spec、解释根因、选择修复方案都由宿主模型
  完成。宿主侧技能（Markdown 工作流）告诉它该调用哪些工具、什么结果才算
  完成。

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

## 为什么选 MCP-first

pivot 之前是 `VSCode 扩展 → LLM 路由 → 技能引擎 → MCP` 这套分层，后来改成
单纯的 MCP，原因是：

* **每个宿主自己就有 agent 循环。** Claude Code / Codex / OpenCode 都自带
  planner、executor 和 evaluator。
* **一个后端，三种宿主。** MCP 是三者的交集，用户可以任选一个宿主。
* **不再有需要维护的路由进程。**

v0.4.0 把同样的思路再往前推了一步。之前的版本仍在部分工具内部调用 LLM
（`spec2rtl`、`code_review`、`timing_fix`、波形调试、testbench 生成、验证
报告），这带来几个问题：宿主模型背后多了一个模型、要多配一个 API key、延迟
和费用翻倍，而且所谓的"检查"其实是一个模型给另一个模型的输出打分。这些
工具已全部删除：原本就是确定性的部分（解析器、检测器、评分器）变成普通
工具，prompt 改写成宿主侧技能正文，每个技能都以工具验证的结果收尾。

## MCP 服务

| MCP | 职责 |
| --- | --- |
| `fpga-project-mcp` | 基于 pyslang 语法树的扫描：模块、端口、实例层级、信号搜索、命名规范。不做 elaboration，参数不求值。 |
| `eda-bridge-mcp` | 所有外部 EDA 工具。包括 `check_rtl`（Verilator `-Wall` + Yosys `proc; check`）、`run_lint`、`run_simulation`（Icarus）、Yosys 综合 / 形式化准备、nextpnr 布局布线、icepack、Vivado batch、Quartus，以及 `score_verification`。v0.4.0 合并了 `yosys-mcp`、`quartus-mcp`、`vibe4fpga-verify-mcp`。 |
| `waveform-mcp-rs` | Rust 实现的 VCD/FST 解析、事件提取、统计、AXI4 解码、信号到 RTL 的映射，以及 `detect_anomalies`（毛刺、X/Z、CDC、AXI、握手检测器）。 |
| `instrument-mcp` | 示波器 CSV 读取、SCPI 抓波（pyvisa）、FFT、仿真与实测对齐，以及 7 类差异分类器。仿真数据以数组形式传入，VCD 解析由 waveform-mcp-rs 负责。实验性。 |
| `datasheet-mcp` | 基于 LlamaIndex + Qdrant 检索 datasheet 和 IP 文档。默认使用本地 embedding；设置 `VIBE4FPGA_EMBED=openai` 并安装 `[openai]` extra 可改用 OpenAI embedding。 |

## 宿主侧技能

技能正文放在它主要依赖的 MCP 旁边：

* `packages/mcp-servers/eda-bridge-mcp/skills/`：`spec2rtl`、`code_review`、
  `testbench_gen`、`timing_fix`、`verification`
* `packages/mcp-servers/waveform-mcp-rs/skills/`：`waveform_debug`
* `packages/mcp-servers/instrument-mcp/skills/`：`instrument_analyze`

每个工作流都以工具检查收尾。比如 `spec2rtl` 只有同时满足下面三条才算完成：
`check_rtl` 没有 error，也没有 latch、多驱动、组合环、未驱动这几类问题；
`run_simulation` 的 verdict 为 `pass`；综合成功。`.claude/skills/` 下手写的
`fpga_flow` 技能负责完整的 6 阶段项目流程，并分派到这些技能。

## 共享库

### `vibe4fpga-platform`

跨平台基础函数，处理 Mac↔Windows 之间最常见的问题：

* `scratch_file(".vvp")` / `scratch_dir(prefix="")`：替代所有硬编码的
  `/tmp/...` 和临时写的 `tempfile.TemporaryDirectory()`。
* `find_tool(name, env_var="...", extra_paths=[...])`：在 Windows 上识别
  `PATHEXT` 和厂商安装路径提示（`VIVADO_ROOT`、`QUARTUS_SH` 等）。
* `async run(cmd, timeout=...)`：给子进程注入 `PYTHONIOENCODING=utf-8` 和
  `PYTHONUTF8=1`；Windows 路径超过 240 字符时自动加 `\\?\` 前缀；超时统一
  抛出 `ProcessTimeoutError`。

### `vibe4fpga-mcp-testkit`

仅供开发使用：一行 fixture `stdio_server_spawn("<mcp-name>")`，用于 Tier 1
smoke 测试。不发布。

## 单个 MCP 的结构

```
packages/mcp-servers/<name>/
  pyproject.toml             对共享库走 path-deps；可选依赖放在 extras
  skill.yaml                 gen-skills 读取的唯一数据源
  skills/<skill>.md          宿主侧工作流正文（由 skill.yaml 的 body_file 引用）
  src/<pkg>/
    server.py                FastMCP 入口 + @mcp.tool() 注册
  tests/
    test_smoke.py            Tier 1：握手 + list_tools
    test_skill_yaml_parity.py  声明的本地工具必须真实存在
    test_*.py                Tier 2：纯逻辑单测
  README.md
```

## 宿主适配器生成

`tools/gen-skills/generate.py` 读取每个 `skill.yaml`，生成：

* `.claude/skills/<id>/SKILL.md`：每个 skill 一个 Claude Code 文件
* `.opencode/commands/<name>.md`：每个 skill 一个 OpenCode 命令文件
* `configs/{claude-mcp-config.json, codex-config.toml, opencode-mcp-config.yaml}`：
  覆盖全部 MCP 的宿主配置片段

skill 的 `tools:` 列表可以写本地工具名，也可以用 `<mcp>.<tool>` 引用其他
MCP 的工具；`body_file:` 指向 Markdown 工作流。生成器只读 YAML，不导入
任何 MCP 代码。它会检查被引用的 MCP 是否存在，并删除源 skill 已被移除的
生成文件；手写的 skill 不带生成器标记，不会被动到。工具是否真实存在由各
MCP 的 parity 测试检查，跨 MCP 引用由 `eda-bridge-mcp/tests/test_fleet_refs.py`
检查。

所有生成物都已提交。CI 会跑 `--check`，发现漂移就让构建失败。

## 测试策略

| 层 | 谁跑 | 断言内容 |
| -- | ---- | ------ |
| 1. Smoke | 每个 MCP，两个 OS | stdio 握手成功；`list_tools` 返回预期的工具集合 |
| 2. 纯逻辑单测 | 解析器、scanner、检测器、评分器 | 确定性输入得到确定性输出；不走网络，不调外部工具 |
| 3. 工具条件 | `eda-bridge-mcp`、`instrument-mcp` | 只有当外部工具（`yosys`、`verilator`、`iverilog`、`vivado`、`quartus_sh`、`pyvisa` 后端）存在时才跑 |
| 4. 工具链 e2e | `make test-e2e`，CI job `toolchain-e2e`（Ubuntu） | 用真实的 iverilog / verilator / yosys 让每个示例依次经过 `check_rtl` → `run_simulation` → `synthesize_generic`；跨 MCP 的 skill 引用都能对应到真实工具 |

已知会失败的示例仿真可以登记在 `test_examples_e2e.py` 的 `KNOWN_SIM_FAILURES`
里，标记为 `xfail(strict=True)`，一旦开始通过测试套件会报出来。v0.4 中这个列表为空。

CI 矩阵：`macos-latest` × `windows-latest` × （6 个 Python 包 + 1 个 Rust
crate），外加 Ubuntu 上的工具链 e2e job。

## 风险登记

* **R7**：`/tmp` 硬编码路径在 Windows 上会失败。缓解：使用
  `platform.scratch_file`，并在 CI 里加 `rg '"/tmp' packages/` 检查。
* **R5**：中文 Windows 的 GBK 控制台会把子进程 stdout 弄成乱码。缓解：
  `platform.run` 强制子进程使用 UTF-8。
* **R1**：Windows 有 260 字符的路径长度限制。缓解：`platform.long_path`
  在需要时自动加 `\\?\` 前缀。
* **厂商工具链未在 CI 中测试**：CI runner 上没有 Vivado 和 Quartus，这部分
  解析器只有基于 fixture 的单测覆盖，相关工具应视为实验性。

## 回滚

`pre-pivot-archive` tag 保存了 pivot 之前的整棵代码树（VSCode 扩展、LLM 路由、
collab-server、技能 monolith）。v0.4.0 删除的 MCP 内部 LLM 工具，可以在
`refactor/deterministic-mcp` 分支之前的 git 历史里找到。
