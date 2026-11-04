# vibe4fpga-verify-mcp (deprecated)

`vibe4fpga-verify-mcp` was merged into [`eda-bridge-mcp`](https://pypi.org/project/eda-bridge-mcp/)
in vibe4fpga v0.4.0. This final release contains no MCP server; its
`verify-mcp` command prints migration instructions and exits with status 1.

```bash
uv tool uninstall vibe4fpga-verify-mcp
uv tool install eda-bridge-mcp
```

Then remove the `verify-mcp` entry from your Claude Code / Codex / OpenCode
config. All of its tools are available from `eda-bridge-mcp` (Quartus'
`get_timing_report` is named `quartus_timing_report` there).
