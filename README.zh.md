# vibe4fpga

> 🌐 **中文** · [English](README.md)

5 个 [Model Context Protocol](https://modelcontextprotocol.io) 服务，为
**Claude Code**、**Codex CLI** 和 **OpenCode** 提供确定性的 FPGA 工具：
项目扫描、RTL 检查、仿真、综合 / 布局布线、波形异常检测、示波器对比和
Datasheet 检索。

这些 MCP 不调用任何 LLM，也不需要 API key。RTL 由 agent 宿主编写和推理，
工具负责运行真实程序（Verilator、Yosys、Icarus、nextpnr、Vivado、Quartus），
并报告实际结果。

跑在 **Windows** 上，在 **macOS** 上开发。

## 快速上手

### 端用户 —— 不需要 clone 仓库

```bash
# macOS / Linux
curl -fsSL https://github.com/QcChin/vibe4fpga/releases/latest/download/install.sh | sh

# Windows (PowerShell)
irm https://github.com/QcChin/vibe4fpga/releases/latest/download/install.ps1 | iex
```

脚本会：检不到 `uv` 自动装一个；从 PyPI 拉 4 个 Python MCP；从本仓库 GitHub
Release 下载 Rust 二进制 `waveform-mcp-rs`（**不需要本地 Rust 工具链**）；自动
探测装好的宿主（Claude Code / Codex CLI / OpenCode），逐个征求合并意见后写
入配置。要锁版本就在 curl 前面加 `VIBE4FPGA_VERSION=v0.4.0`。

再安装 MCP 要驱动的开源 EDA 工具：

```bash
brew install icarus-verilog verilator yosys      # macOS
sudo apt install iverilog verilator yosys        # Debian / Ubuntu
# Windows：OSS CAD Suite —— https://github.com/YosysHQ/oss-cad-suite-build
```

从 v0.3 升级：`yosys-mcp`、`quartus-mcp`、`vibe4fpga-verify-mcp` 已合并进
`eda-bridge-mcp`。请执行 `uv tool uninstall yosys-mcp quartus-mcp
vibe4fpga-verify-mcp`，并删掉宿主配置里对应的条目。

### 贡献者 / 从源码装

```bash
git clone https://github.com/QcChin/vibe4fpga.git && cd vibe4fpga
make install         # 每个包跑 uv sync（不把 console-script 暴露到 PATH，也不动宿主配置）
make bootstrap       # 每个包 uv tool install . + cargo install + 合并宿主配置
```

`make install` 是最简贡献者路径；`make bootstrap` 是 `install.sh` 的本地源码版。

## 你能拿到什么

### 5 个 MCP 服务

| MCP | 工具数 | 亮点 |
| --- | ----- | --- |
| **fpga-project-mcp** | 6 | 基于 pyslang 的扫描：模块、端口、层级、信号搜索、命名规范 |
| **eda-bridge-mcp** | 23 | `check_rtl`（Verilator + Yosys）· Icarus 仿真 · Yosys / nextpnr · 确定性的 `score_verification` · Vivado 和 Quartus（实验性） |
| **waveform-mcp-rs** | 7 | Rust VCD/FST 解析 · AXI4 解码 · RTL 源映射 · `detect_anomalies`（毛刺、X/Z、CDC、AXI、握手） |
| **instrument-mcp** | 8 | CSV / SCPI 抓波 · FFT · 仿真与实测对齐，以及 7 类差异分类器（实验性） |
| **datasheet-mcp** | 6 | 基于 LlamaIndex + Qdrant 检索 datasheet / IP 文档，默认使用本地 embedding |

### 宿主侧技能

`spec2rtl`、`code_review`、`testbench_gen`、`timing_fix`、`verification`、
`waveform_debug`、`instrument_analyze` 是给宿主模型用的工作流，不是 MCP 工具。
每个技能告诉宿主该调用哪些工具，以及什么结果才算完成，例如"`check_rtl`
没有问题，且仿真 verdict 为 `pass`"。技能正文在
`packages/mcp-servers/*/skills/*.md`，在各自的 `skill.yaml` 中声明，再由
[`tools/gen-skills/`](tools/gen-skills/) 渲染成 Claude Code skill、OpenCode
命令和 Codex alias。

### 共享库

* [`vibe4fpga-platform`](packages/shared/platform/) —— 跨平台 scratch
  路径（Windows 上不再被 `/tmp` 坑），tool 发现（认 PATHEXT 和厂商安装
  变量），异步 `run()` 自动给子进程注入 UTF-8 以避免中文 Windows 上的
  GBK 乱码。
* `vibe4fpga-mcp-testkit` —— 仅供开发使用的 stdio 测试夹具。

## 目录结构

```
packages/
  shared/                      vibe4fpga-{platform, mcp-testkit}
  mcp-servers/
    fpga-project-mcp/          项目扫描（pyslang）
    eda-bridge-mcp/            检查 · 仿真 · Yosys/nextpnr · Vivado · Quartus · 评分
      skills/                  spec2rtl · code_review · testbench_gen · timing_fix · verification
    waveform-mcp-rs/           VCD/FST · AXI4 · RTL 映射 · 异常检测器（Rust）
    instrument-mcp/            示波器抓波 + 仿真/实测对比
    datasheet-mcp/             PDF 检索（向量化，不是聊天）
tools/gen-skills/              skill.yaml → 各宿主配置的生成器
configs/                       已生成、已提交的宿主配置片段
.claude/skills/                每个 skill 的 SKILL.md（已生成）
.opencode/commands/            每个 skill 的 command.md（已生成）
examples/                      saturating_counter、demo_uart_rx（e2e 回归输入）
docs/                          架构 / 接入 / 系统准备文档
```

## 进一步阅读

* [`docs/architecture.md`](docs/architecture.md) —— MCP-first 设计决策
* [`docs/integration-claude-code.md`](docs/integration-claude-code.md) —— 配 Claude Code
* [`docs/integration-codex.md`](docs/integration-codex.md) —— 配 Codex CLI
* [`docs/integration-opencode.md`](docs/integration-opencode.md) —— 配 OpenCode
* [`docs/windows-setup.md`](docs/windows-setup.md) —— Vivado PATH、VISA 驱动、长路径、UTF-8
* [`docs/mac-dev-setup.md`](docs/mac-dev-setup.md) —— 在 Mac 上开发、瞄准 Windows 目标

## 状态

- 5 个 MCP 服务 **v0.4.0**（Python 3.11 – 3.12，Rust stable）
- Mac + Win CI 矩阵覆盖 6 个 Python 包 + 1 个 Rust crate
- `toolchain-e2e` CI job（Ubuntu，用 apt 安装 iverilog / verilator / yosys）
  运行 `make test-e2e`：对每个示例执行 `check_rtl` → `run_simulation` →
  `synthesize_generic`。所有示例都通过。`demo_uart_rx` 第一次真正跑仿真时
  发现了 1 个 RTL bug 和 3 个 testbench bug，均已修复（见
  [`examples/demo_uart_rx/README.md`](examples/demo_uart_rx/README.md)）。
- 漂移检测：`tools/gen-skills/generate.py --check` 在宿主适配器与
  `skill.yaml` 不一致时让 CI 失败
- 硬编码路径检测：`rg '"/tmp' packages/` 必须返回零命中
- Vivado 和 Quartus 路径只在装了这两个工具的机器上才会被测试

## 许可证

MIT。
