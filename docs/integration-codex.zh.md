# 接入 —— Codex CLI

> 🌐 **中文** · [English](integration-codex.md)

## 前置条件

* **uv** 0.4+
* **Python** 3.11 或 3.12
* **Codex CLI**（`npm install -g @openai/codex` 或类似方式，以官方文档为准）
* **开源 EDA 工具**：iverilog、verilator、yosys（见
  [`integration-claude-code.zh.md`](integration-claude-code.zh.md#前置条件)）
* 可选：从源码构建 `waveform-mcp-rs` 需要 **Rust stable**；厂商工具和仪器
  相关工具需要 **Vivado / Quartus / nextpnr / pyvisa**

不需要 API key：这些 MCP 不调用任何 LLM。

## 装上各 MCP

和 Claude Code 一样：运行 README 里的安装脚本，或者 clone 后执行 `make bootstrap`，
也可以在每个包目录里运行 `uv tool install .`。

## 配置 `~/.codex/config.toml`

生成器在 [`configs/codex-config.toml`](../configs/codex-config.toml) 写了一份
可以直接粘贴的片段，把它追加到你的 Codex 配置里（Windows 路径为
`%USERPROFILE%\.codex\config.toml`）：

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

如果厂商工具不在 PATH 上，可以加一个内联的 env 表：

```toml
[mcp_servers.eda-bridge-mcp]
command = "eda-bridge-mcp"
env = { VIVADO_ROOT = "C:\\Xilinx\\Vivado\\2024.2" }
```

只有 `datasheet-mcp` 会读 `OPENAI_API_KEY`，而且仅在你设置
`VIBE4FPGA_EMBED=openai`、主动选用 OpenAI embedding 时才会读。

## 技能（Skills）

`make gen-skills` 会用和 Claude Code skill 相同的来源生成两份给 Codex 用的文件：

* 仓库根目录的 `AGENTS.md`，由 `CLAUDE.md` 派生（给在 vibe4fpga 仓库本身工作的 agent 看的说明）。
* `.agents/skills/<id>/SKILL.md`，原样镜像 `.claude/skills`，包括手写的 `fpga_flow` 各阶段文档。

每个 MCP 工具的 `description`（来自 `list_tools`）也写明了它检查什么、返回什么。要在你自己的 RTL 项目里用这些工作流，在项目的 `AGENTS.md` 或 prompt 里引用对应的 `.agents/skills/<id>/SKILL.md` 即可。

每个 `skill.yaml` 里的 `codex_alias` 字段（比如 `spec2rtl` 对应 `s2r`）是一个
可以在 prompt 里提到的简写。

## 验证

用你所装 Codex 版本的 MCP 列表命令查看已配置的服务，5 个都应显示为已连接。然后：

```bash
codex "scan the project in ./rtl and list modules with their ports"
```

Codex 应该会调用 `fpga-project-mcp.scan_project`。

## 排错

| 现象 | 原因 | 解决办法 |
| --- | --- | --- |
| `command not found: fpga-project-mcp` | 入口不在 PATH 上 | 在 MCP 包里运行 `uv tool install .`；确认 `~/.local/bin`（mac）或 `%USERPROFILE%\.local\bin`（win）在 PATH 上 |
| `mcp_server ...: transport closed` | MCP 启动时崩溃 | 手动运行二进制，看 stderr；最常见的原因是 Python 版本不对或缺依赖 |
| Codex 看不到某个工具 | 该工具不在 `list_tools` 里 | 确认 `skill.yaml` 与 `@mcp.tool()` 注册一致（`skill_yaml_parity` 测试会检查这一点） |
| 调用 Vivado / Quartus / Yosys 时出现 `ProcessTimeoutError` | 外部工具太慢或没装 | 查看对应 MCP README 的 Environment 一节；可用的覆盖变量包括 `VIVADO_ROOT`、`QUARTUS_SH`、`YOSYS_PATH` |
