# 端到端演示

> 🌐 **中文** · [English](demo-walkthrough.md)

一个 10 分钟的演示，跑完整的闭环：宿主模型写代码，确定性工具负责检查。以很小的
[`saturating_counter`](../examples/saturating_counter/) DUT 为例。

**前置条件：**
* 已安装各 MCP（运行 README 里的安装脚本，或 `make bootstrap`）
* Claude Code / Codex / OpenCode 已按 `configs/` 里的片段配置好
* macOS 上 `brew install icarus-verilog verilator yosys`，Ubuntu 上
  `sudo apt install iverilog verilator yosys`，Windows 上用 OSS CAD Suite

不需要 API key。下面每一步都是你在 agent 宿主里输入的 prompt：宿主自己的模型
负责写代码和推理，并调用 MCP 工具检查结果。

---

## 1 · 根据 spec 写 RTL

**Prompt：**
> Use spec2rtl to build me a 4-bit up/down saturating counter.
> It should clamp at `4'hF` when counting up and `4'h0` when counting
> down rather than wrapping. Expose `at_max` / `at_min` status flags.
> Active-low synchronous reset, 100 MHz target clock.

**过程：**
* `spec2rtl` skill 让宿主先提取设计意图，追问阻塞性的歧义（饱和计数器没有
  这类歧义），然后按 skill 里的 RTL 规则写代码。
* 写完后宿主调用 `eda-bridge-mcp.check_rtl` 检查文件。有 `error`、`latch`、
  `multi_driver`、`comb_loop` 或 `undriven` 问题就修复后重新检查，最多 3 轮。

结果应该和
[`examples/saturating_counter/saturating_counter.v`](../examples/saturating_counter/saturating_counter.v)
差不多。

---

## 2 · 评审 RTL

**Prompt：**
> Now run code_review on it.

**过程：**
* `eda-bridge-mcp.check_rtl` 运行 Verilator `-Wall` 和 Yosys `proc; check`，
  返回 `{findings, error_count, warning_count, by_category, tools_missing}`。
* 宿主先报告工具给出的问题，再对工具无法证明的部分（CDC、复位覆盖、有符号数、
  spec 意图）给出自己的判断，并标明这是判断。

对参考计数器，`check_rtl` 报告 0 个 error，也没有 latch / 多驱动 / 组合环问题。

---

## 3 · 写 testbench 并仿真

**Prompt：**
> Write a self-checking testbench for the counter with testbench_gen. Cover
> reset recovery, saturation at both bounds, and the enable-held-low case.

**过程：**
* 宿主按 skill 的规则写 testbench。这些规则兼容 Icarus `-g2012`：用过程式
  检查，最后输出一行 `PASS` 或 `FAIL: <n> errors`，带 watchdog，不用
  covergroup。
* `eda-bridge-mcp.run_simulation` 用 `iverilog -g2012` 编译、`vvp` 运行，
  并解析日志：
  * 统计 PASS / FAIL / `$error` / `$fatal` / assertion 标记；
  * 把统计结果归纳成一个 `verdict` ∈ `{pass, fail, error, unclear}`。
* 宿主反复迭代，直到 verdict 为 `pass`。`unclear`（没有任何标记）不算完成。

```json
{
  "success":  true,
  "verdict":  "pass",
  "summary":  { "pass_count": 5, "fail_count": 0, ... },
  "stdout":   "...",
  "vcd_path": null
}
```

参考 testbench 见
[`examples/saturating_counter/tb_saturating_counter.sv`](../examples/saturating_counter/tb_saturating_counter.sv)。

---

## 4 · 测试失败时调试波形

假设 verdict 是 `fail`，可以问：

> Use waveform_debug on `saturating_counter.vcd`. Focus on count and dir.

**过程：**
* `waveform-mcp-rs.detect_anomalies` 运行 5 个确定性检测器（毛刺、X/Z、CDC、
  AXI、握手超时），返回检测结果、推断出的时钟和压缩后的事件描述。
* 宿主用 `extract_signal_events` 查看每个问题附近的事件，用 `map_signal_to_rtl`
  找到驱动该信号的代码，然后根据这些证据解释根因并给出修复方案。

---

## 5 · 综合

**Prompt：**
> Synthesize it for iCE40 and tell me the resource usage.

`eda-bridge-mcp.synthesize_ice40` 运行 Yosys 并返回单元统计。参考计数器的结果是
12 个 `SB_LUT4`、4 个 `SB_DFFER`、4 个 `SB_CARRY`，即
`cells: {lut: 12, ff: 4, ...}`。

---

## 6 · 给本次验证打分

**Prompt：**
> Score this verification run with the verification skill.

**过程：**
* 宿主把真实的 lint 输出和仿真日志传给 `eda-bridge-mcp.score_verification`。
  也可以附上一份 `spec_check_results`，这是宿主自己逐条读 spec 整理出来的。
* 评分是确定性的，返回
  `{stages, score, verdict, breakdown, notes, missing_stages}`。
* 阈值：**PASS ≥ 85**，**REVIEW 60–84**，**FAIL < 60**。缺少 lint 或仿真报告，
  或者仿真日志里没有 PASS/FAIL 标记时，verdict 最高只能是 REVIEW。

---

## 本演示**不**覆盖的内容

* **厂商工具链**：Vivado（`run_synthesis`）和 Quartus（`compile_quartus_project`）
  需要装好对应工具，CI 里不跑。
* **布局布线**：`pnr_ice40` / `pnr_ecp5` 需要 PATH 上有 nextpnr。
* **示波器对比**：`instrument-mcp.analyze_instrument_diff` 需要一份 CSV 抓波，
  或者一台真实示波器加 `pyvisa` 后端。

完整的 MCP 列表见 [`docs/architecture.zh.md`](architecture.zh.md)。

---

## 离线预演

没有 agent 宿主时，也可以跑和 CI e2e job 相同的闭环：

```bash
make test-e2e     # 对 examples/ 执行 check_rtl → run_simulation → synthesize_generic
```

或者手动运行参考 testbench：

```bash
cd examples/saturating_counter
iverilog -g2012 -o tb.vvp saturating_counter.v tb_saturating_counter.sv
vvp tb.vvp
```
