# 接入 —— Claude Code

> 🌐 **中文** · [English](integration-claude-code.md)

## 前置条件

* **uv** 0.4+（`curl -LsSf https://astral.sh/uv/install.sh | sh`）
* **Python** 3.11 或 3.12（`mcp` SDK 还不支持 3.13）
* **Claude Code**（[安装](https://claude.com/claude-code)）
* MCP 要驱动的**开源 EDA 工具**：
  macOS 用 `brew install icarus-verilog verilator yosys`，
  Debian/Ubuntu 用 `sudo apt install iverilog verilator yosys`，
  Windows 用 [OSS CAD Suite](https://github.com/YosysHQ/oss-cad-suite-build)
* 可选：从源码构建 `waveform-mcp-rs` 需要 **Rust stable**；厂商工具和仪器
  相关工具需要 **Vivado / Quartus / nextpnr / pyvisa**

不需要 API key：这些 MCP 不调用任何 LLM。

## 装上各 MCP

普通用户：运行 [README](../README.zh.md#快速上手) 里的安装脚本。

从源码安装：

```bash
make install     # 每个包跑 uv sync
make bootstrap   # 每个包 uv tool install .，Rust 部分 cargo install，并合并宿主配置
```

也可以进入各个包，逐个安装：

```bash
cd packages/mcp-servers/fpga-project-mcp
uv sync --all-extras
uv tool install .   # 把 `fpga-project-mcp` 放到 PATH 上
```

对 `eda-bridge-mcp`、`instrument-mcp`、`datasheet-mcp` 重复上面的步骤；Rust
MCP 用 `cargo install --path packages/mcp-servers/waveform-mcp-rs` 安装。

## 配置 `~/.claude.json`

生成器在 [`configs/claude-mcp-config.json`](../configs/claude-mcp-config.json)
提供了一份可以直接粘贴的片段，把其中的 `mcpServers` 对象合并进你的宿主配置：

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

如果厂商工具不在 PATH 上，可以加一个 `env` 块指定位置，例如在
`eda-bridge-mcp` 上写 `"env": { "VIVADO_ROOT": "C:\\Xilinx\\Vivado\\2024.2" }`。
完整的可选变量列表见各 MCP 的 `skill.yaml` 和生成出来的 SKILL.md。

Windows 上配置文件在 `%USERPROFILE%\.claude.json`，macOS 上在 `~/.claude.json`。

从 v0.3 升级：删掉旧的 `quartus-mcp`、`yosys-mcp`、`verify-mcp` 条目（它们已
合并进 `eda-bridge-mcp`），以及所有 `ANTHROPIC_*` / `VIBE4FPGA_LLM` 的 env 块。

## 技能（Skills）

仓库自带 `.claude/skills/`，每个宿主侧工作流对应一个 SKILL.md。每个 skill 告诉
Claude 该调用哪些确定性工具，以及什么结果才算完成。只要这个目录在 Claude Code
能看到的项目里，它就会被自动发现（clone 本仓库，或把 `.claude/skills/` 复制到
你的项目里）。

| Skill | 主要工具 | 触发意图 |
| --- | --- | --- |
| `spec2rtl` | `eda-bridge-mcp.check_rtl`、`run_simulation`、`synthesize_generic` | "spec"、"rtl"、"verilog from english" |
| `code_review` | `eda-bridge-mcp.check_rtl`、`run_lint` | "review"、"lint"、"cdc"、"latch" |
| `testbench_gen` | `eda-bridge-mcp.run_simulation`、`waveform-mcp-rs.detect_anomalies` | "testbench"、"tb"、"simulate" |
| `timing_fix` | `eda-bridge-mcp.get_timing_report`、`quartus_timing_report`、`pnr_ice40` | "timing"、"slack"、"wns"、"fmax" |
| `verification` | `eda-bridge-mcp.score_verification` | "verify"、"sign-off"、"coverage" |
| `waveform_debug` | `waveform-mcp-rs.detect_anomalies`、`extract_signal_events` | "waveform"、"vcd"、"glitch"、"stall" |
| `instrument_analyze` | `instrument-mcp.analyze_instrument_diff` | "oscilloscope"、"scope"、"measured vs sim" |
| `fpga_flow`（手写） | 分派到上面各个 skill | FPGA / HDL 设计意图 |

## 验证

重启 Claude Code，开一个对话，运行 `/mcp`，5 个服务都应显示为已连接。

然后输入一个能匹配 skill 触发条件的 prompt：

> Write an RTL module for a 4-bit saturating counter with asynchronous reset. Use spec2rtl.

Claude 会自己写 Verilog，调用 `eda-bridge-mcp.check_rtl` 检查，再写 testbench
并调用 `run_simulation`。只有检查没有问题、仿真 verdict 为 `pass`，它才会报告
模块完成。

## 排错

| 现象 | 原因 | 解决办法 |
| --- | --- | --- |
| 某个服务起不来 | MCP 不在 PATH 上 | 在对应包目录里运行 `uv tool install .`（Rust MCP 用 `cargo install --path .`），然后重启 Claude Code |
| `check_rtl` 返回 `tools_missing: ["verilator"]` 或 `["yosys"]` | EDA 工具没装或不在 PATH 上 | 按前置条件安装，或设置 `YOSYS_PATH` |
| `run_simulation` 返回 `iverilog not found in PATH` | 没装 Icarus | 安装 `icarus-verilog` / `iverilog` |
| 工具返回 `ToolNotFoundError: vivado` | Vivado 不在 PATH 上，也没设置 `VIVADO_ROOT` | 在 `env` 块里设置 `VIVADO_ROOT`，或把 Vivado 的 `bin/` 加到 PATH |
| 工具输出里中文乱码 | 中文 Windows 的 GBK 控制台 | `vibe4fpga-platform` 已经处理；如果仍有问题，见 [`windows-setup.zh.md`](windows-setup.zh.md) |
| 斜杠菜单里看不到 skill | Claude Code 当前项目里没有 `.claude/skills/` | 把本仓库 clone 到工作区，或把 `.claude/skills/` 复制到项目根目录 |
