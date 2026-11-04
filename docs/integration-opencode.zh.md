# 接入 —— OpenCode

> 🌐 **中文** · [English](integration-opencode.md)

## 前置条件

* **uv** 0.4+
* **Python** 3.11 或 3.12
* **OpenCode**（[安装](https://opencode.ai)）
* **开源 EDA 工具**：iverilog、verilator、yosys（见
  [`integration-claude-code.zh.md`](integration-claude-code.zh.md#前置条件)）
* 可选：从源码构建 `waveform-mcp-rs` 需要 **Rust stable**；厂商工具和仪器
  相关工具需要 **Vivado / Quartus / nextpnr / pyvisa**

不需要 API key：这些 MCP 不调用任何 LLM。

## 装上各 MCP

运行 README 里的安装脚本，或者 clone 后执行 `make bootstrap`，也可以在每个包
目录里运行 `uv tool install .`。

## 配置 OpenCode

OpenCode 从 `%APPDATA%\opencode\config.json`（Windows）或
`~/.config/opencode/config.json`（macOS/Linux）读取 MCP 配置。也可以在项目根
目录放一个 `.opencode/opencode.json`，按项目单独配置。

生成器输出在
[`configs/opencode-mcp-config.yaml`](../configs/opencode-mcp-config.yaml)，
把其中的 `mcp:` 块转成 JSON 后粘贴进你的配置：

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

如果厂商工具不在 PATH 上，可以用 `env` 对象指定位置，例如在 `eda-bridge-mcp`
上写 `"env": { "QUARTUS_ROOTDIR": "C:\\intelFPGA_lite\\23.1\\quartus" }`。

## 命令（Skills）

仓库自带 `.opencode/commands/`，每个宿主侧工作流对应一个 `command.md`。把这个
目录复制到项目根目录（或直接 clone 本仓库），OpenCode 就会把它们显示为斜杠命令：

```
/spec2rtl       写 RTL → eda-bridge-mcp.check_rtl → run_simulation → synthesize_generic
/review         eda-bridge-mcp.check_rtl，再由宿主检查 CDC / 复位 / spec 意图
/gen-tb         写 testbench → eda-bridge-mcp.run_simulation，直到 verdict 为 pass
/timing         eda-bridge-mcp.get_timing_report / quartus_timing_report / pnr_ice40
/score-verify   eda-bridge-mcp.score_verification
/debug-wave     waveform-mcp-rs.detect_anomalies → extract_signal_events → map_signal_to_rtl
/analyze-diff   instrument-mcp.analyze_instrument_diff
```

每个命令文件都列出了它用到的 MCP 工具和工作流步骤。

## 验证

启动 `opencode`，列出 MCP 服务，5 个都应显示为已连接。然后试一下：

```
/spec2rtl Write a 4-bit saturating counter with synchronous reset.
```

OpenCode 的模型会先写 RTL，再调用 `check_rtl` 和 `run_simulation`，并报告工具
返回的结果。

## 排错

| 现象 | 原因 | 解决办法 |
| --- | --- | --- |
| 斜杠命令列表里没有 | OpenCode 当前项目里没有 `.opencode/commands/` | 把本仓库 clone 到工作区，或把 `.opencode/commands/` 复制到项目根目录 |
| `mcp.fpga-project-mcp: exited immediately` | MCP 启动时崩溃 | 直接运行二进制，看 stderr；最常见的原因是缺 Python 依赖或 Python 版本不对 |
| `check_rtl` 报告 `tools_missing` | verilator 或 yosys 不在 PATH 上 | 按前置条件安装 |
| 工具输出乱码（Windows） | GBK 控制台，stdout 不是 UTF-8 | `vibe4fpga-platform` 已经处理；如果仍有问题，启动 OpenCode 前先执行 `set PYTHONUTF8=1` |
