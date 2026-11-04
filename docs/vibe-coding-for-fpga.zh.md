# 用 AI 重新想象 FPGA 开发 · vibe4fpga 上手指南

> 一份写给 FPGA 工程师的「氛围编程」(Vibe Coding) 实践手册。
>
> 不堆术语，不画大饼。只想说清楚一件事：**当 AI 真的懂硬件、能驱动工具链、还守得住开发流程时，RTL 开发可以轻松多少。**

---

> 💡 **怎么读这份文档**
>
> | 如果你… | 直接看 |
> |---|---|
> | 只想知道这是个啥 | [一、Vibe Coding 是什么](#一vibe-coding到底是什么) |
> | 想动手装一个 | [二、三个助手怎么选怎么装](#二三个-ai-助手怎么选怎么装) |
> | 想了解为什么这么设计 | [三、设计思路](#三vibe4fpga-的来龙去脉) |
> | 想看它到底能干啥 | [四、能力地图](#四能力地图5-个工具集) · [五、实战流程](#五实战从一句话到比特流) |
> | **在内网 / 涉密环境** | [六、离线与涉密环境](#六离线--内网--涉密环境) ⭐ |

---

## 一、Vibe Coding 到底是什么

### 把人和 AI 的分工，调了个位置

2025 年初，Andrej Karpathy（OpenAI 创始团队成员）提出了 **Vibe Coding（氛围编程）** 这个词。核心不是「让 AI 替你写完代码然后撒手」，而是一次分工的重新洗牌——

```mermaid
flowchart LR
    You["👤 你<br/>描述意图 · 架构判断 · 最终把关"]
    AI["🤖 AI 助手<br/>起草 RTL · 写 testbench<br/>跑工具链 · 解析波形"]
    Result["📦 产物<br/>可审查 · 可追溯"]

    You -->|"自然语言说需求"| AI
    AI -->|"完成体力活"| Result
    Result -->|"你审查 / 打回 / 签字"| You

    style You fill:#e8f0fe,stroke:#4285f4,stroke-width:2px
    style AI fill:#e6f4ea,stroke:#34a853,stroke-width:2px
    style Result fill:#fef7e0,stroke:#fbbc04,stroke-width:2px
```

你从「打字员 + 架构师 + 调试员」三合一，回归到你最该做的那个角色：**架构师与评审员**。剩下的体力活，交出去。

| | 🐢 传统方式 | ⚡ Vibe Coding |
|---|---|---|
| **你做的** | 敲每行代码、查每个语法、盯每次仿真日志 | 描述意图、审查结果、做关键决策 |
| **AI 做的** | 顶多补全几个词 | 起草 RTL、写 testbench、驱动工具链、解释波形、定位 bug |
| **你的精力花在** | 重复劳动 | 真正需要工程判断的地方 |

### 为什么 FPGA 工程师，过去一直被 AI 落下

软件工程师早就用上 AI 写代码了。但 RTL 的世界一直在门外，因为通用 AI 撞上三堵墙：

```mermaid
flowchart TD
    W1["🧱 墙一：不懂硬件的坑<br/>写出综合成锁存器、有 CDC 风险、<br/>复位覆盖不全的 RTL，还浑然不觉"]
    W2["🧱 墙二：够不着工具链<br/>不能跑 Vivado 综合、不能解析时序、<br/>不能打开 VCD、更读不了示波器"]
    W3["🧱 墙三：没有流程纪律<br/>跳过需求和架构，直接吐代码——<br/>而这恰恰是 FPGA 最讲究的前置链"]

    W1 --> Fix["✅ vibe4fpga<br/>把 FPGA 领域知识 + EDA 工具 + 流程纪律<br/>全部封装成 AI 能直接调用的工具"]
    W2 --> Fix
    W3 --> Fix

    style W1 fill:#fce8e6,stroke:#ea4335
    style W2 fill:#fce8e6,stroke:#ea4335
    style W3 fill:#fce8e6,stroke:#ea4335
    style Fix fill:#e6f4ea,stroke:#34a853,stroke-width:2px
```

### 一个直观对比

同样是写一个 8-N-1 UART 接收器：

> **过去**：翻 spec → 手画状态机 → 一行行敲 Verilog → 手写 testbench → 跑 iverilog 盯日志 → 出错了打开 GTKWave 一个信号一个信号看 → 综合看时序 → 手动改流水线……
>
> **现在**，你只需要说一句：
>
> > *"我要一个 8-N-1、115200 波特、50MHz 的 UART 接收器。帮我从需求一路走到可仿真的 RTL + testbench。"*
>
> AI 会**按 6 个阶段、每阶段产出一份你能审阅的文档**，在该调工具时自动调用：生成 RTL → 做 10 项 FPGA 专项检查 → 生成自检 testbench → 跑仿真 → 解析波形。你的工作变成：在每个关键节点点头，或打回。

> ⚠️ **一句要紧的话**：Vibe coding ≠ 盲信 AI。RTL 关乎硬件，错了代价大。AI 负责把 80% 的体力活做掉、把问题摆到你面前，**最终的对错判断永远是你的**。vibe4fpga 特意设计了「每阶段必须人工签字才能往下走」的关卡——就是为了守住这条线。

---

## 二、三个 AI 助手怎么选怎么装

Vibe coding 需要一个「会用工具的 AI 助手」做载体。目前主流的三个，vibe4fpga **全部支持**——挑顺手的一个即可。

### 三者对比

| | **Claude Code** | **Codex CLI** | **OpenCode** |
|---|---|---|---|
| 出品方 | Anthropic | OpenAI | 开源社区 |
| 默认模型 | Claude (Opus/Sonnet) | GPT 系列 | 任意（可接 Claude/GPT/**本地模型**） |
| 形态 | CLI + 桌面 App + IDE 插件 | 终端 CLI | 终端 CLI（开源） |
| 技能支持 | ✅ 原生最完整 | ⚠️ 靠工具描述 | ✅ 斜杠命令 |
| **适合谁** | 想要最顺滑、能联网 | 已在用 GPT 生态 | **想换模型 / 内网 / 要可审计** |

> 🎯 **给你的建议**
> - **能联网、想省心** → 选 **Claude Code**（技能支持最完整，文档最全）。
> - **内网 / 涉密、要接本地模型** → 选 **OpenCode**（换模型后端最友好、完全开源可审计，详见[第六节](#六离线--内网--涉密环境)）。

### 它们靠什么调用工具？—— MCP 协议

三个助手能用上 vibe4fpga，靠的是一个叫 **MCP（模型上下文协议）** 的标准。把它想成「AI 助手的 USB 接口」：

```mermaid
flowchart TD
    subgraph Hosts["① 你挑一个助手"]
        direction LR
        H1["Claude Code"]
        H2["Codex CLI"]
        H3["OpenCode"]
    end

    Hosts -->|"② MCP 协议<br/>(stdio JSON-RPC)"| Core["③ vibe4fpga · 5 个工具集"]

    Core --> G1["📐 设计<br/>扫工程 · RTL 检查 · 时序报告"]
    Core --> G2["⚙️ 验证<br/>testbench · 仿真 · 综合 · 打分"]
    Core --> G3["🔬 调试<br/>波形 · 示波器 · 芯片手册"]

    style Hosts fill:#e8f0fe,stroke:#4285f4
    style Core fill:#e6f4ea,stroke:#34a853,stroke-width:2px
    style G1 fill:#fef7e0,stroke:#fbbc04
    style G2 fill:#fef7e0,stroke:#fbbc04
    style G3 fill:#fef7e0,stroke:#fbbc04
```

你不用懂 MCP 的细节，把现成的配置片段贴对就行。

### 安装：一行命令搞定

vibe4fpga 提供一键脚本，**自动**装好全部工具、并写进你已装助手的配置：

```bash
# macOS / Linux
curl -fsSL https://github.com/QcChin/vibe4fpga/releases/latest/download/install.sh | sh

# Windows（PowerShell）
irm https://github.com/QcChin/vibe4fpga/releases/latest/download/install.ps1 | iex
```

脚本会：① 没有 `uv` 就自动装 → ② 从 PyPI 拉 4 个 Python 工具集 → ③ 下载 Rust 波形工具（无需装 Rust）→ ④ 自动检测助手并合并配置。

另外还要装好工具集要驱动的开源 EDA 工具：macOS 上 `brew install icarus-verilog verilator yosys`，Ubuntu 上 `sudo apt install iverilog verilator yosys`，Windows 上用 OSS CAD Suite。

> 📌 前置：**Python 3.11 或 3.12**（`mcp` SDK 暂不支持 3.13）。Windows 是一等公民——项目从第一天就在 Mac + Windows 双平台 CI 上测。

### 配置文件位置（手动配置时）

配置片段在仓库 `configs/` 里都有现成的，直接贴：

| 助手 | 配置文件 | 片段来源 | 验证命令 |
|---|---|---|---|
| Claude Code | `~/.claude.json` | `configs/claude-mcp-config.json` | 对话里输入 `/mcp` |
| Codex CLI | `~/.codex/config.toml` | `configs/codex-config.toml` | 用 Codex 的 MCP 列表命令 |
| OpenCode | `~/.config/opencode/config.json` | `configs/opencode-mcp-config.yaml` | `/mcp list` |

> Windows 上路径前缀换成 `%USERPROFILE%` / `%APPDATA%`。配完后验证应看到 5 个 server 都 `connected`。不需要任何 API key。

---

## 三、vibe4fpga 的来龙去脉

### 为什么做它

市面上的 AI 编程工具几乎全为 Web/App 工程师而生。一位 FPGA 工程师打开任何一个，都会撞上前面说的三堵墙。**vibe4fpga 就是为补上这三堵墙而生**——把 FPGA 领域知识、EDA 工具、开发流程纪律，全部封装成 AI 能直接调用的工具集。

### 一个关键决定：MCP-first

项目最早是个「VSCode 插件 + 自研 LLM 路由 + 技能引擎」的复杂分层。后来推倒重来，改成纯 **MCP-first**——理由很硬核：

```mermaid
flowchart LR
    Old["❌ 旧架构<br/>VSCode插件 → 自研路由<br/>→ 技能引擎 → MCP<br/>(在重造 agent 轮子)"]
    Old -->|"推倒重来"| New["✅ MCP-first<br/>仓库只出 5 个 MCP 工具集<br/>任一助手接入即用"]

    New --> R1["每个助手自带 agent 大脑<br/>规划-执行-评估，无需自研"]
    New --> R2["MCP 是三个助手的最大公约数<br/>不被任何厂商绑死"]
    New --> R3["没有额外常驻进程<br/>工具只跑确定性程序，不调模型"]

    style Old fill:#fce8e6,stroke:#ea4335
    style New fill:#e6f4ea,stroke:#34a853,stroke-width:2px
```

### 两个「不写在功能列表里，却天天救命」的工程决定

**① 跨平台不掉链子（尤其是中文 Windows）。**
军工/工业环境大量用 Windows，且常是中文系统。项目强制所有子进程走 UTF-8（否则 GBK 控制台会把工具输出变成乱码）、自动处理 Windows 260 字符路径限制、用统一临时目录抽象替代硬编码 `/tmp`（在 Windows 上会崩）。这些坑都被 `vibe4fpga-platform` 共享库统一接管。

**② 工具不调模型，推理交给你选的助手。**
v0.4.0 起，所有 MCP 工具都是确定性的：跑真实程序（Verilator、Yosys、Icarus、nextpnr、Vivado、Quartus）或解析器，返回结构化事实，不调用任何大模型，也不需要 API key。写 RTL、读 spec、解释根因，都由助手自己的模型完成。这样做有两个好处：

- 不再是「一个模型给另一个模型打分」。一个模块算不算完成，由 `check_rtl` 和仿真 verdict 说了算。
- 用哪个模型、模型部署在哪，完全由助手决定。内网场景见[第六节](#六离线--内网--涉密环境)。

---

## 四、能力地图：5 个工具集

下面每个工具都是**确定性**的：解析、扫描或者跑工具链，结果可复现。

| 工具集 | 工具数 | 能帮你做的事 |
|---|:---:|---|
| **fpga-project-mcp** | 6 | 基于 pyslang 扫工程：模块、端口、层次、信号搜索、命名规范 |
| **eda-bridge-mcp** | 23 | `check_rtl`（Verilator + Yosys 结构检查）· Icarus 仿真 · Yosys 综合 / nextpnr 布线 / 比特流 · 验证打分 · Vivado 和 Quartus（实验性） |
| **waveform-mcp-rs** | 7 | Rust 原生 VCD/FST 解析 · AXI4 解码 · 信号映射回 RTL · `detect_anomalies`（毛刺 / X-Z / CDC / AXI / 握手检测） |
| **instrument-mcp** | 8 | CSV / SCPI 抓波 · FFT · 实测与仿真对齐 + 7 类差异分类（实验性） |
| **datasheet-mcp** | 6 | 对芯片手册 / IP 文档做向量检索，默认使用本地 embedding |

### 七个宿主侧技能，你日常最常用

这些技能是给助手看的工作流说明，不是 MCP 工具。每个技能规定该调哪些工具、什么结果才算完成。

| 技能 | 助手怎么做 | 什么算完成 |
|---|---|---|
| 🧩 **spec2rtl** | 提意图 → 阻塞歧义先问你 → 按 RTL 规则写代码 → `check_rtl` → 写 testbench 仿真 → 综合 | `check_rtl` 无问题、仿真 verdict 为 `pass`、综合成功 |
| 🔍 **code_review** | 先报 `check_rtl` 的工具结论，再补充 CDC / 复位覆盖 / spec 意图等人工判断 | 工具结论和判断分开标注 |
| ⏱️ **timing_fix** | 读真实时序结果（Vivado / Quartus / nextpnr），按流水线 → 重构 → 多周期约束的顺序修 | 改完重跑，报告前后 WNS |
| 🌊 **waveform_debug** | `detect_anomalies` 找异常 → 看异常附近的事件 → 映射回 RTL → 解释根因 | 修复后重跑检测，异常消失 |
| 🧪 **testbench_gen** | 写兼容 Icarus 的自检 testbench → `run_simulation` | verdict 为 `pass`（`unclear` 不算） |
| 📡 **instrument_analyze** | 对齐实测与仿真，7 类差异分类，重点看可疑项和异常项 | 每个异常都给出下一步测量方法 |
| 📊 **verification** | 把真实的 lint / 仿真报告交给 `score_verification` 打分 | 缺报告或仿真不确定时最高只算 REVIEW |

---

## 五、实战：从一句话到比特流

### 王牌玩法：fpga_flow 六阶段工作流

vibe4fpga 最有价值的不是单个工具，而是一个叫 **fpga_flow** 的「流程纪律」技能。它把资深工程师脑子里那套「先想清楚再动手」固化成 AI 必须遵守的流程——每阶段产出一份**可审查、可进版本库**的文档，每阶段**必须你签字才能往下**：

```mermaid
flowchart TD
    P1["1️⃣ 需求 Requirements<br/>要做什么·为什么·I/O 表<br/>📄 01_requirements.md"]
    P2["2️⃣ 架构 Architecture<br/>框图·时钟域·数据流·顶层模块<br/>📄 02_architecture.md"]
    P3["3️⃣ 模块规格 Module Spec<br/>端口表·状态机·流水线·边界<br/>📄 03_module_specs/*.md"]
    P4["4️⃣ RTL 编码<br/>助手写 RTL → check_rtl 检查<br/>📄 rtl/*.v + 04_rtl_review/*.md"]
    P5["5️⃣ 验证 Verification<br/>写 tb → 跑仿真 → 波形调试 → 打分<br/>📄 tb/*.sv + 05_verification/*.md"]
    P6["6️⃣ 收尾 Closure<br/>综合→时序报告→时序修复<br/>📄 06_closure/*.md"]

    P1 -->|"✍️ 你签字"| P2
    P2 -->|"✍️ 你签字"| P3
    P3 -->|"✍️ 你签字<br/>(零 ERROR 才解锁)"| P4
    P4 -->|"✍️ 你签字"| P5
    P5 -->|"✍️ 打分≥PASS 才解锁"| P6

    style P1 fill:#e8f0fe,stroke:#4285f4
    style P2 fill:#e8f0fe,stroke:#4285f4
    style P3 fill:#fef7e0,stroke:#fbbc04
    style P4 fill:#fef7e0,stroke:#fbbc04
    style P5 fill:#e6f4ea,stroke:#34a853
    style P6 fill:#e6f4ea,stroke:#34a853
```

**它的硬规则（永不打破）：**
- 🔒 模块规格(阶段3)没批准前，**绝不写 RTL**——规格是代码的锚。
- 🔒 验证(阶段5)没到 PASS/REVIEW 前，**绝不跑综合**——不在没验证的 RTL 上浪费时间。
- 🔒 **绝不自动跨阶段**——每次往下都要你明确说「批准」。
- 🔒 架构列了 4 个模块，规格阶段就得产出 4 份——**不偷偷漏掉**。

### 一次真实交互长什么样

以那个最小演示（饱和计数器）为例，你和助手的对话是这样流动的：

```mermaid
sequenceDiagram
    participant You as 👤 你
    participant Host as 🤖 助手
    participant EDA as eda-bridge-mcp
    participant WF as waveform-mcp-rs

    You->>Host: 用 spec2rtl 做个 4 位饱和计数器，<br/>封顶不回绕，带 at_max/at_min，100MHz
    Note over Host: 助手自己写 RTL
    Host->>EDA: check_rtl(files)
    EDA-->>Host: findings（Verilator + Yosys）
    Note over Host: 有问题就改，再查
    Host->>EDA: run_simulation(tb, rtl)
    EDA-->>Host: verdict: pass ✅
    Note over You,WF: 若 verdict=fail…
    Host->>WF: detect_anomalies(vcd)
    WF-->>Host: 异常列表 + 时钟 + 事件摘要
    Host->>EDA: synthesize_ice40(rtl)
    EDA-->>Host: 12 LUT · 4 FF
```

你全程只说人话，工具调用由助手自动完成；每一步的结论都来自真实工具的输出。

### 一个真实的例子，以及它暴露的问题

仓库 `examples/demo_uart_rx/` 是一个 UART 接收器示例（115200 波特、50MHz、8-N-1），按 fpga_flow 从需求一路做到 RTL 和 testbench。它的 RTL 和 testbench 是用 v0.3 的旧版 LLM 管线生成的，当时机器上没装 iverilog/yosys，所以**从来没真正仿真过**。

v0.4 把它接入了 e2e 回归，用真实工具一跑，结论是：

- `check_rtl` 和综合都通过；
- 两个 testbench 原本根本编译不过 Icarus（用了 covergroup 和 `$past`）。修好兼容性后，`uart_baud_gen` 有 1 个复位恢复检查失败，`uart_rx` 的 6 个场景全部失败。
- 用 `waveform-mcp-rs.extract_signal_events` 看波形后定位到：1 个 RTL bug（IDLE 状态按电平而不是按下降沿检测起始位，帧错误后线路仍为低就会误启动一帧），以及 3 个 testbench bug（比特时长少算了 16 倍、在帧结束后才开始监听 `rx_valid`、复位恢复检查差 1 个周期）。
- 修复后两个仿真都通过，`score_verification` 分别为 100 和 94（PASS）。

这正是 v0.4 把「模型自检」换成「工具验证」的原因：旧管线给这份代码打过分，但它在仿真器里并不成立。而且其中的 RTL bug 是不符合 spec 的问题，结构检查（`check_rtl`）也看不出来，只有仿真能发现。细节和复现方法见该示例的 README。

### 边界要清楚

诚实地说，它有边界：**时序闭环靠助手按 timing_fix 的流程手动迭代** · **Vivado / Quartus 流程需要装对应工具，CI 里不测** · **布局布线需要 nextpnr 在 PATH** · **示波器关联需要实物示波器或 CSV 抓波**。

---

## 六、离线 / 内网 / 涉密环境

> ⭐ 这一节，专门为军工 / 内网 / 物理隔离环境写——也是实际工作里最关键的一点：**云端 AI 在内网根本用不了，那这套工具还能用吗？能。**

### 核心结论：可以不联网用

vibe4fpga 的 MCP 工具全部是确定性的，本来就只在本机跑外部 EDA 工具，**不联网、不调模型、不需要 API key**。需要模型的只有助手本身，所以内网能不能用，取决于你选的助手能不能接内网模型：

```mermaid
flowchart TD
    Tools["vibe4fpga MCP 工具"] --> Det["🔧 全部确定性<br/>扫工程·check_rtl·仿真·综合<br/>解析波形·跑 Yosys/Quartus"]
    Det --> DetR["✅ 完全不需联网"]
    Host["🤖 助手（推理）"] --> Local["🏠 接内网部署的模型<br/>数据全程不出内网"]

    style Det fill:#e6f4ea,stroke:#34a853
    style Local fill:#e6f4ea,stroke:#34a853,stroke-width:2px
```

OpenCode 支持配置本地或自定义模型（比如内网的 Ollama），具体写法见 OpenCode 自己的文档。vibe4fpga 这边不需要任何模型相关的配置。

唯一会访问外部服务的是 `datasheet-mcp` 的可选 OpenAI embedding（`VIBE4FPGA_EMBED=openai`）。默认用的是本地 embedding 模型，只是首次运行时需要把模型权重下载到本机，内网环境要提前拷进去。

### 推荐的内网部署形态

```mermaid
flowchart LR
    subgraph LAN["🔒 物理隔离内网（不连外网 ⛔）"]
        direction LR
        WS["💻 工作机<br/>OpenCode + vibe4fpga MCP"]
        GPU["🖥️ GPU 推理机<br/>Ollama + 本地模型<br/>(Qwen / DeepSeek)"]
        EDA["🛠️ 本机 EDA<br/>Vivado / Quartus / iverilog"]

        WS -->|"内网请求"| GPU
        WS -->|"驱动 & 解析"| EDA
    end

    style LAN fill:#f8f9fa,stroke:#5f6368,stroke-width:2px
    style WS fill:#e8f0fe,stroke:#4285f4
    style GPU fill:#e6f4ea,stroke:#34a853
    style EDA fill:#fef7e0,stroke:#fbbc04
```

- **助手选 OpenCode**：接本地/自定义模型最友好，且完全开源、可审计。
- **模型**：内网一台带 GPU 的推理机跑 Ollama，加载开源代码模型，由 OpenCode 直接连接。
- **EDA 工具**：Vivado/Quartus/ModelSim 照常本机跑，vibe4fpga 只去驱动、解析。

### 离线安装与数据安全

一键脚本默认从公网拉包，内网用不了。离线方案：在能联网的机器 `git clone` 仓库 + 用 `uv` 下成离线包，拷进内网后从本地源 `make install`；Rust 波形工具预编译好二进制拷进去即可。

| 你担心的 | vibe4fpga 的应对 |
|---|---|
| 代码/spec 会上传云端吗 | MCP 工具不联网；助手接内网模型，数据就不出内网 |
| 工具会偷偷联网吗 | MCP 工具只在本机跑程序；datasheet 默认本地 embedding；可在网络层封禁出网 |
| 是不是黑盒 | 全开源 (MIT)，可逐行审计；助手选开源的 OpenCode |
| Windows 中文乱码/路径坑 | 已被 `vibe4fpga-platform` 统一接管 |

> ⚠️ **合规提醒**：是否允许在涉密环境引入开源工具与本地模型，**务必先走单位的保密与软件准入流程**。本文只说明技术可行，不构成合规建议；模型权重与依赖包来源也需按规审查。

---

## 七、五分钟上手清单 & 常见问题

### ✅ 上手清单

- [ ] 装 Python 3.11 或 3.12
- [ ] 选一个助手：Claude Code（省心）/ OpenCode（内网换模型）/ Codex CLI
- [ ] 跑一键安装脚本（联网）或离线安装（内网）
- [ ] 装开源 EDA 工具：iverilog、verilator、yosys
- [ ] 内网场景：在助手里配置内网模型（vibe4fpga 本身不需要模型配置）
- [ ] 验证：`/mcp`（或助手的 MCP 列表命令）看 5 个 server 是否 `connected`
- [ ] 跑一遍饱和计数器最小演示，体感一下
- [ ] 真实项目里直接说：「帮我用 fpga_flow 走一遍 XXX 设计」

### ❓ 常见问题

**它会取代我吗？**
不会。它取代的是「敲字、查语法、盯日志、翻波形」这些体力活。架构决策、需求把关、最终签字仍是你的——fpga_flow 强制把这些判断点交还给你。

**AI 生成的 RTL 能信吗？**
把它当「一个会犯错但很快的初级工程师的初稿」。所以每个技能都以工具验证收尾：`check_rtl`、仿真 verdict、综合结果、确定性打分。demo_uart_rx 就是反例：模型觉得没问题，仿真器说不行。最终签字的是你。

**我用国产 FPGA（Gowin / 紫光同创 / 复旦微）怎么办？**
spec2rtl / code_review / testbench_gen / waveform_debug 用的是 Verilator、Yosys、Icarus 和 VCD 解析，**与厂商工具链无关**，照样能用。综合/布线段目前接 Vivado/Quartus/Yosys，国产工具链可走「生成标准 RTL → 导入厂商工具」，或后续扩展对应 MCP。

**必须联网吗？**
MCP 工具本身不联网。助手需要的模型可以部署在内网，见[第六节](#六离线--内网--涉密环境)。

**在哪看更深入的文档？**
`docs/architecture.zh.md`（架构）· `docs/demo-walkthrough.zh.md`（10 分钟演示）· `docs/integration-*.zh.md`（逐助手接入）· `docs/windows-setup.zh.md`（Windows 配置）· `examples/demo_uart_rx/`（真实示例）。

---

> **写在最后**
>
> Vibe coding 不是让你少懂硬件——恰恰相反，它把你从重复劳动里解放出来，让你有更多精力放在真正需要工程判断的地方。
>
> 愿这套工具，能让你的每一次 RTL 开发，都轻松一点点。 🛠️✨
