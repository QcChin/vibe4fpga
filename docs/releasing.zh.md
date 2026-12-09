# 发版

> 🌐 **中文** · [English](releasing.md)

5 个 Python 包（`vibe4fpga-platform` + 4 个 MCP；`mcp-testkit` 只用于开发，
不发布）加上 Rust MCP，用同一个 tag 发布。工作流在
[`.github/workflows/release.yml`](../.github/workflows/release.yml)。

已经不再发布的包：

* `waveform-mcp`（Python）：v0.3.0 并入 Rust 的 `waveform-mcp-rs`。
* `vibe4fpga-llm-client`：v0.4.0 删除，因为已经没有 MCP 调用 LLM。
* `yosys-mcp`、`quartus-mcp`、`vibe4fpga-verify-mcp`：v0.4.0 合并进
  `eda-bridge-mcp`。

后三个会从 `packages/deprecated/<name>/` 发布最后一个**墓碑版本** 0.4.0：带
`Development Status :: 7 - Inactive` 分类、以 "DEPRECATED" 开头的简介，命令行入口只打印
迁移步骤并以状态 1 退出。v0.4.0 tag 会发布它们；之后把 `deprecated/*` 从 release 矩阵里删掉。
不要再把这些包作为真正的 MCP 加回来。

PyPI 没有"标记项目弃用"的 API。墓碑版本发布后，项目 owner 还可以在各项目的 PyPI 页面
（Manage → Releases → Options → Yank）**yank** 掉 0.2.0 及更早的版本。被 yank 的版本在精确
指定版本号时仍可安装，不会破坏已有用户。

## PyPI 一次性配置

PyPI 发布默认关闭：在开启之前 `python-publish` job 会被跳过，GitHub Release 照常发布。
要开启，先完成下面的步骤，再添加仓库变量 `PYPI_PUBLISH=true`
（Settings → Secrets and variables → Actions → Variables）。

PyPI trusted publishing 要求每个项目先在 PyPI 上存在，并把本仓库和工作流登记为
trusted publisher。每个包做一次：

1. 在 https://pypi.org 注册或登录
2. 创建项目占位：
   * 进入 **Your projects → Publishing → Add a pending publisher**
   * 填写：
     - PyPI Project Name：对应包 `pyproject.toml` 里的 `name =`
     - Owner：你的 GitHub 组织或用户名
     - Repository name：`vibe4fpga`
     - Workflow name：`release.yml`
     - Environment name：`release`（必须和 publish job 里的
       `environment: release` 一致）
3. 对其余包重复以上步骤。

| 路径 | PyPI 名 |
| ---- | ------- |
| `packages/shared/platform` | `vibe4fpga-platform` |
| `packages/mcp-servers/fpga-project-mcp` | `fpga-project-mcp` |
| `packages/mcp-servers/eda-bridge-mcp` | `eda-bridge-mcp` |
| `packages/mcp-servers/instrument-mcp` | `instrument-mcp` |
| `packages/mcp-servers/datasheet-mcp` | `datasheet-mcp` |

## GitHub environment

在仓库里建一个 `release` environment（Settings → Environments →
New environment → `release`）。可以：

* 要求 publish job 运行前有 reviewer 审批（第一次验证 trusted publishing
  时建议开启）
* 如果除了 OIDC 还需要别的东西，可以加 secret。按现在的写法，工作流**不需要**
  任何 secret，`GITHUB_TOKEN` 会自动提供。

## 发版步骤

```bash
# 1. 更新有变动的 pyproject.toml / Cargo.toml 的版本号。
#    各 MCP 和 Rust crate 版本保持同步（目前是 0.4.0）；
#    vibe4fpga-platform 单独计版本。

# 2. 本地检查：
make gen-skills-check    # 没有漂移
make test                # tier 1+2 全绿
make test-e2e            # 需要 PATH 上有 iverilog + verilator + yosys

# 3. 提交最后的改动，push，打 tag：
git tag -a v0.4.0 -m "Release 0.4.0"
git push origin develop
git push origin v0.4.0
```

push tag 会触发 `.github/workflows/release.yml`，job 的执行顺序如下：

```
ci ─► preflight ──┬─► python-build（5 个包，并行）  ──┬─► python-publish（OIDC）
                  │                                  │
                  └─► rust-build  （4 个 target，并行）─┤
                                                     ▼
                                              github-release
```

`ci` 就是 `ci.yml` 里的完整测试（Windows 上的 Python + Rust 测试、工具链 e2e、
drift 和 `/tmp` 检查），失败则不构建也不发布。`ci.yml` 没有分支 / PR 触发，
只在推 tag 时运行，或在 Actions 页面手动触发。

某个 `python-build` 矩阵格失败，只会跳过它对应的 `python-publish`，不影响其他包的发布。
`rust-build` 在 Ubuntu 上构建 Linux target，在 `windows-latest` 上构建 Windows target。
不提供 macOS 预编译包：托管 macOS runner 一直排不上，macOS 用户用 `cargo install` 自行编译。`github-release` 只等 `python-build` 和
`rust-build`，不等 `python-publish`，所以 PyPI 失败（比如还没配 trusted publishing）
不会挡住 GitHub Release。

## Dry-run

用 `workflow_dispatch` 手动触发，并设置 `dry_run=true`：

* 会跑 `preflight` + `python-build` + `rust-build`
* **跳过** `python-publish` 和 `github-release`

适合在 release candidate 分支上验证 wheel 能否构建，而不真正发布。

## 包名

Python MCP 都用不带前缀的包名发布（`fpga-project-mcp`、`eda-bridge-mcp` 等）。
`configs/*` 里的宿主配置片段引用的是入口名，两者一致。

## 发布之后

* 在一台干净的机器上验证安装：
  ```bash
  uv tool install eda-bridge-mcp
  uv tool list | grep eda-bridge-mcp
  ```
  然后把它加到宿主里，确认 `/mcp`（Claude Code）显示为已连接。
* 在团队常用的渠道里发通知。
