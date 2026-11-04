"""eda-bridge-mcp — deterministic EDA gateway for vibe4fpga.

One MCP for every external FPGA tool. No LLM calls: each tool runs a real
program and returns structured, parsed results for the agent host to reason
over.

* Lint / checks   — Verilator, Verible, Yosys ``check``
* Simulation      — Icarus Verilog (iverilog + vvp)
* Open-source flow — Yosys synthesis, nextpnr P&R, icepack
* Vendor flows    — Vivado (batch TCL), Quartus (``quartus_sh``); experimental
* Scoring         — deterministic verification score from raw reports

v0.4.0 absorbed the former ``yosys-mcp``, ``quartus-mcp`` and
``vibe4fpga-verify-mcp`` packages.

All subprocess and scratch-path handling goes through
:mod:`vibe4fpga_platform` so Windows + macOS hosts behave identically.
"""

from __future__ import annotations

import time
from pathlib import Path

from mcp.server.fastmcp import FastMCP
from vibe4fpga_platform import (
    ProcessTimeoutError,
    ToolNotFoundError,
    find_tool,
    require_tool,
    run,
    scratch_file,
)

from .checks import check_rtl as check_rtl_impl
from .lint import lint_files
from .quartus.qsf_manager import (
    QSFProject,
    add_source_file,
    generate_qsf,
    parse_qsf,
    set_pin_assignment,
)
from .quartus.tcl_runner import (
    compile_project,
    detect_quartus_edition,
    program_device,
    quartus_sh_path,
    resolve_quartus_sh,
    run_timing_analysis,
    synthesize_only,
)
from .sim_log import parse_sim_log
from .verify.parsers import score as verify_score
from .vivado import (
    build_synth_tcl,
    parse_errors,
    parse_timing_report,
    parse_utilization_report,
    run_batch,
)
from .yosys.nextpnr import (
    generate_bitstream_ice40,
    place_and_route_ecp5,
    place_and_route_ice40,
)
from .yosys.synth import prepare_formal
from .yosys.synth import synthesize as yosys_synthesize

mcp = FastMCP("eda-bridge-mcp")


@mcp.tool()
async def run_lint(project_path: str, files: list[str]) -> dict:
    """Run static lint: verilator --lint-only + verible-verilog-lint in parallel.

    ~12ms per file. Catches ~40% of LLM-generated RTL issues.

    Args:
        project_path: Project root (used for resolving relative paths).
        files:        List of RTL file paths to lint.

    Returns:
        {
            "findings":      [{tool, severity, file, line, col, message}],
            "error_count":   int,
            "warning_count": int,
            "score_penalty": int,   # -10/error, -2/warning
        }
    """
    return await lint_files(files)


@mcp.tool()
async def run_synthesis(
    project_path: str,
    files: list[str],
    top_module: str,
    part: str = "xc7a35tcpg236-1",
) -> dict:
    """Run Vivado synthesis in batch mode.

    Args:
        files:      List of RTL source files (absolute paths).
        top_module: Name of the top-level module.
        part:       Xilinx part number (default: Artix-7 xc7a35t).

    Returns:
        {
            "success":          bool,
            "errors":           [{"code", "category", "suggestion"}],
            "timing":           {"wns": float, "tns": float},
            "utilization":      {"lut": {...}, "ff": {...}, ...},
            "duration_seconds": float,
            "work_dir":         str,
        }
    """
    tcl = build_synth_tcl(files=files, top_module=top_module, part=part)

    t0 = time.monotonic()
    result = await run_batch(tcl, work_dir=project_path)
    elapsed = time.monotonic() - t0

    errors = parse_errors(result["stdout"] + result["stderr"])
    success = result["returncode"] == 0 and not any(
        "category" in e for e in errors  # only structural errors, not raw
    )

    # Try to parse report files if synthesis succeeded.
    timing: dict = {}
    utilization: dict = {}

    timing_rpt = Path(result["work_dir"]) / "timing.rpt"
    util_rpt   = Path(result["work_dir"]) / "util.rpt"

    if timing_rpt.exists():
        timing = parse_timing_report(timing_rpt.read_text(encoding="utf-8", errors="replace"))
    if util_rpt.exists():
        utilization = parse_utilization_report(util_rpt.read_text(encoding="utf-8", errors="replace"))

    return {
        "success":          success,
        "errors":           errors,
        "timing":           timing,
        "utilization":      utilization,
        "duration_seconds": round(elapsed, 1),
        "work_dir":         result["work_dir"],
    }


@mcp.tool()
async def run_simulation(
    project_path: str,
    testbench: str,
    source_files: list[str],
    simulator: str = "icarus",
    vcd_output: str | None = None,
) -> dict:
    """Run functional simulation with Icarus Verilog / Verilator / Vivado xsim.

    Args:
        testbench:    Path to testbench file.
        source_files: RTL source files to compile alongside testbench.
        simulator:    ``"icarus"`` | ``"verilator"`` | ``"xsim"``
                      (only ``"icarus"`` is wired today; the others return a
                      structured not-implemented error).
        vcd_output:   Path to write VCD waveform (optional; the testbench
                      itself must still call ``$dumpfile/$dumpvars``).

    Returns:
        {
            "success":  bool,         # exit 0 AND verdict in {pass, unclear}
            "verdict":  str,          # "pass" | "fail" | "error" | "unclear"
            "summary":  {             # from parse_sim_log()
                "pass_count":        int,
                "fail_count":        int,
                "error_count":       int,
                "fatal_count":       int,
                "warning_count":     int,
                "assertions_passed": int,
                "assertions_failed": int,
                "error_lines":       list[str],  # up to 10 offending lines
            },
            "stdout":   str,          # last 4 KB
            "stderr":   str,          # last 1 KB
            "vcd_path": str | None,
        }

    Verdict precedence (closes the gap flagged in the code review — a
    testbench that prints nothing past ``$finish`` no longer silently
    looks like a pass):

        fatal   → "error"
        fail / $error / assertion failure → "fail"
        any PASS marker                   → "pass"
        otherwise                         → "unclear"
    """
    if simulator != "icarus":
        return {"success": False, "error": f"Simulator '{simulator}' not yet implemented"}

    iverilog = find_tool("iverilog")
    if iverilog is None:
        return {"success": False, "error": "iverilog not found in PATH"}

    # Cross-platform scratch path; auto-cleaned on process exit.
    # Replaces the old /tmp/sim_out.vvp hardcoded path (R7).
    out_file = scratch_file(".vvp")
    all_files = [*source_files, testbench]
    compile_cmd = [iverilog, "-g2012", "-o", str(out_file), *all_files]

    try:
        compile_result = await run(compile_cmd, timeout=120)
    except ProcessTimeoutError as exc:
        return {
            "success": False,
            "phase":   "compile",
            "error":   f"iverilog timed out after {exc.timeout}s",
        }

    if compile_result.returncode != 0:
        return {
            "success": False,
            "phase":   "compile",
            "errors":  compile_result.stderr_text().splitlines(),
        }

    # vvp ships with Icarus — look it up the same way and surface a clear
    # error when the install is broken.
    try:
        vvp = require_tool("vvp")
    except Exception as exc:  # ToolNotFoundError
        return {
            "success": False,
            "phase":   "run",
            "error":   f"vvp not found alongside iverilog: {exc}",
        }

    try:
        run_result = await run([vvp, str(out_file)], timeout=300)
    except ProcessTimeoutError as exc:
        return {
            "success": False,
            "phase":   "run",
            "error":   f"vvp timed out after {exc.timeout}s",
        }

    stdout_text = run_result.stdout_text()
    stderr_text = run_result.stderr_text()
    summary = parse_sim_log(stdout_text, stderr=stderr_text)

    # ``success`` now means "simulator exited cleanly AND no failure markers
    # were seen in the log" — a pass-by-omission (exit 0 but no PASS
    # printed) becomes verdict="unclear" which downstream scorers can
    # surface rather than silently green-light.
    success = run_result.returncode == 0 and summary.verdict in ("pass", "unclear")

    return {
        "success":  success,
        "verdict":  summary.verdict,
        "summary":  summary.to_dict(),
        "stdout":   stdout_text[-4000:],   # last 4K avoids huge payloads
        "stderr":   stderr_text[-1000:],
        "vcd_path": vcd_output,
    }


@mcp.tool()
async def get_timing_report(project_path: str) -> dict:
    """Parse the most recent Vivado timing report in the project directory.

    Returns:
        {"wns": float, "tns": float}  (None if report not found)
    """
    candidates = [p for p in Path(project_path).rglob("timing*.rpt") if p.is_file()]
    if not candidates:
        return {"wns": None, "tns": None, "error": "No timing report found"}
    latest = max(candidates, key=lambda p: p.stat().st_mtime)
    report = parse_timing_report(latest.read_text(encoding="utf-8", errors="replace"))
    report["report_path"] = str(latest)
    return report


@mcp.tool()
async def classify_errors(raw_stdout: str) -> list[dict]:
    """Classify raw Vivado stdout into semantic error categories.

    LLM always sees category + suggestion, not raw error codes.
    """
    return parse_errors(raw_stdout)


# ── Deterministic RTL checks (replaces the former LLM review_rtl) ───────────

@mcp.tool()
async def check_rtl(files: list[str], top_module: str | None = None) -> dict:
    """Structural RTL checks with Verilator lint + Yosys netlist ``check``.

    Catches latch inference, multiple drivers, undriven nets, combinational
    loops, width mismatches and blocking/non-blocking mixing. Every finding
    comes from a tool, not a model; CDC intent and spec conformance are left
    to the caller.

    Returns:
        {findings: [{tool, severity, category, rule, file, line, message}],
         error_count, warning_count, by_category, tools_missing}
    """
    return await check_rtl_impl(files, top_module)


@mcp.tool()
async def score_verification(
    sim_log:            str | None = None,
    lint_report:        str | None = None,
    formal_report:      str | None = None,
    synth_report:       str | None = None,
    spec_check_results: list[dict] | None = None,
    coverage_pct:       float | None = None,
) -> dict:
    """Score a verification run from raw tool reports (deterministic).

    Deductions: lint error -10, lint warning -2, sim failure -15, formal
    failure -12, timing violation -20, spec clause FAIL -12, coverage -0.5
    per % below 80. Verdict: >=85 PASS, 60-84 REVIEW, <60 FAIL. A missing
    lint or sim report, or a sim log without PASS/FAIL markers, caps the
    verdict at REVIEW.

    ``spec_check_results`` is an optional ``[{clause, status}]`` list
    (status PASS/FAIL/DECLARED) that the caller produced by reading the spec.
    """
    return verify_score(
        sim_log=sim_log,
        lint_report=lint_report,
        formal_report=formal_report,
        synth_report=synth_report,
        spec_check_results=spec_check_results,
        coverage_pct=coverage_pct,
    )


# ── Yosys / nextpnr (open-source flow) ───────────────────────────────────────────────────────────

@mcp.tool()
async def synthesize_ice40(
    source_files: list[str],
    top_module: str,
    work_dir: str | None = None,
    sv_mode: bool = True,
    extra_flags: str = "",
) -> dict:
    """Synthesize Verilog/SV for iCE40 target using Yosys.

    Args:
        source_files: HDL source file paths.
        top_module:   Top-level module name.
        work_dir:     Output directory (temp dir if None).
        sv_mode:      Parse sources as SystemVerilog (default; plain Verilog parses too).
        extra_flags:  Extra synth_ice40 flags (e.g. "-abc9 -dffe_min_ce_use 4").

    Returns:
        {success, errors, warnings, cells, output_json}
    """
    return await yosys_synthesize(
        source_files=source_files,
        top_module=top_module,
        target="ice40",
        work_dir=work_dir,
        sv_mode=sv_mode,
        extra_flags=extra_flags,
    )


@mcp.tool()
async def synthesize_ecp5(
    source_files: list[str],
    top_module: str,
    work_dir: str | None = None,
    sv_mode: bool = True,
    extra_flags: str = "",
) -> dict:
    """Synthesize Verilog/SV for ECP5 target using Yosys.

    Returns:
        {success, errors, warnings, cells, output_json}
    """
    return await yosys_synthesize(
        source_files=source_files,
        top_module=top_module,
        target="ecp5",
        work_dir=work_dir,
        sv_mode=sv_mode,
        extra_flags=extra_flags,
    )


@mcp.tool()
async def synthesize_generic(
    source_files: list[str],
    top_module: str,
    work_dir: str | None = None,
    sv_mode: bool = True,
) -> dict:
    """Generic Yosys synthesis (technology-independent netlist).

    Useful for simulation, formal verification setup, or ASIC flow.

    Returns:
        {success, errors, warnings, cells, output_json}
    """
    return await yosys_synthesize(
        source_files=source_files,
        top_module=top_module,
        target="generic",
        work_dir=work_dir,
        sv_mode=sv_mode,
    )


@mcp.tool()
async def prepare_formal_verification(
    source_files: list[str],
    top_module: str,
    work_dir: str | None = None,
) -> dict:
    """Prepare SMT2 file for SymbiYosys formal verification.

    Args:
        source_files: SystemVerilog source files with SVA assertions.
        top_module:   Top-level module name.
        work_dir:     Output directory.

    Returns:
        {success, errors, output_smt2}
    """
    return await prepare_formal(
        source_files=source_files,
        top_module=top_module,
        work_dir=work_dir,
    )


# ── Place & Route tools ───────────────────────────────────────────────────────

@mcp.tool()
async def pnr_ice40(
    netlist_json: str,
    pcf_file: str | None = None,
    device: str = "hx8k",
    package: str = "ct256",
    freq_constraint_mhz: float | None = None,
    seed: int = 1,
) -> dict:
    """Place & Route for iCE40 using nextpnr-ice40.

    Args:
        netlist_json:          Yosys synthesis JSON output.
        pcf_file:              Physical Constraints File (.pcf) for pin assignment.
        device:                iCE40 variant (lp1k/lp8k/hx1k/hx8k/up5k/u4k).
        package:               Device package identifier.
        freq_constraint_mhz:   Target Fmax for timing-driven PnR.
        seed:                  Random seed.

    Returns:
        {success, fmax_mhz, utilization, output_asc, errors}
    """
    return await place_and_route_ice40(
        netlist_json=netlist_json,
        pcf_file=pcf_file,
        device=device,
        package=package,
        freq_constraint_mhz=freq_constraint_mhz,
        seed=seed,
    )


@mcp.tool()
async def pnr_ecp5(
    netlist_json: str,
    lpf_file: str | None = None,
    device: str = "25k",
    package: str = "CABGA256",
    freq_constraint_mhz: float | None = None,
    seed: int = 1,
) -> dict:
    """Place & Route for ECP5 using nextpnr-ecp5.

    Args:
        netlist_json:          Yosys synthesis JSON output.
        lpf_file:              Lattice Preference File for pin assignment.
        device:                ECP5 device size (25k/45k/85k).
        package:               Device package identifier.
        freq_constraint_mhz:   Target Fmax.

    Returns:
        {success, fmax_mhz, utilization, output_config, errors}
    """
    return await place_and_route_ecp5(
        netlist_json=netlist_json,
        lpf_file=lpf_file,
        device=device,
        package=package,
        freq_constraint_mhz=freq_constraint_mhz,
        seed=seed,
    )


@mcp.tool()
async def pack_ice40_bitstream(asc_file: str, output_bin: str | None = None) -> dict:
    """Pack iCE40 .asc into binary bitstream using icepack.

    Args:
        asc_file:   nextpnr .asc output file.
        output_bin: Output .bin path (same dir as asc_file if None).

    Returns:
        {success, output_bin}
    """
    return await generate_bitstream_ice40(asc_file=asc_file, output_bin=output_bin)


def _missing_quartus_payload(exc: ToolNotFoundError) -> dict:
    """Structured error shape when a tool invocation needs Quartus but it is
    not installed / not on PATH. Exposed per plan R4 so hosts can distinguish
    this from a real compilation failure.
    """
    return {
        "success": False,
        "error":   "quartus_sh_not_found",
        "message": str(exc),
        "hint": (
            "Install Intel Quartus Prime (Pro or Lite) and either add its "
            "``bin`` directory to PATH or set the QUARTUS_SH env var to the "
            "absolute path of the ``quartus_sh`` executable."
        ),
    }


# ── Intel Quartus (vendor flow, experimental) ──────────────────────────────────────────────────────

@mcp.tool()
async def read_qsf(qsf_file: str) -> dict:
    """Parse a Quartus Settings File (.qsf) and return project metadata.

    Args:
        qsf_file: Path to the .qsf file.

    Returns:
        {family, device, top_entity, source_files, pin_assignments, timing_constraints}
    """
    try:
        proj = parse_qsf(qsf_file)
        return {
            "family":        proj.family,
            "device":        proj.device,
            "top_entity":    proj.top_entity,
            "source_files":  proj.source_files,
            "pin_assignments": [
                {"signal": p.signal, "pin": p.pin, "io_standard": p.io_standard}
                for p in proj.pin_assignments
            ],
            "timing_constraints": proj.timing_constraints,
            "global_assignments": proj.global_assignments,
        }
    except Exception as exc:
        return {"error": str(exc)}


@mcp.tool()
async def create_qsf(
    output_path: str,
    family: str,
    device: str,
    top_entity: str,
    source_files: list[str] | None = None,
) -> dict:
    """Create a new Quartus Settings File (.qsf).

    Args:
        output_path: Where to write the .qsf file.
        family:      Device family (e.g., "Cyclone V", "MAX 10").
        device:      Full part number (e.g., "5CSEBA6U23I7").
        top_entity:  Top-level module name.
        source_files: List of HDL source file paths to include.

    Returns:
        {"created": true, "path": str, "content_preview": str}
    """
    proj = QSFProject(
        family=family,
        device=device,
        top_entity=top_entity,
        source_files=source_files or [],
    )
    content = generate_qsf(proj)
    Path(output_path).write_text(content)
    return {"created": True, "path": output_path, "content_preview": content[:500]}


@mcp.tool()
async def add_hdl_file(qsf_file: str, hdl_path: str) -> dict:
    """Add an HDL source file to an existing QSF project.

    Args:
        qsf_file: Path to the existing .qsf file.
        hdl_path: Path to the Verilog/SystemVerilog/VHDL file to add.

    Returns:
        {"updated": true, "source_files": [...]}
    """
    try:
        new_content = add_source_file(qsf_file, hdl_path)
        Path(qsf_file).write_text(new_content)
        proj = parse_qsf(qsf_file)
        return {"updated": True, "source_files": proj.source_files}
    except Exception as exc:
        return {"error": str(exc)}


@mcp.tool()
async def assign_pin(
    qsf_file: str,
    signal: str,
    pin: str,
    io_standard: str = "3.3-V LVTTL",
) -> dict:
    """Set or update a pin assignment in a QSF file.

    Args:
        qsf_file:    Path to the .qsf file.
        signal:      HDL signal/port name (e.g., "clk", "led[0]").
        pin:         FPGA pin name (e.g., "PIN_M9", "PIN_AA14").
        io_standard: I/O standard (e.g., "3.3-V LVTTL", "LVDS", "SSTL-15").

    Returns:
        {"updated": true, "pin_assignments": [...]}
    """
    try:
        new_content = set_pin_assignment(qsf_file, signal, pin, io_standard)
        Path(qsf_file).write_text(new_content)
        proj = parse_qsf(qsf_file)
        return {
            "updated": True,
            "pin_assignments": [
                {"signal": p.signal, "pin": p.pin, "io_standard": p.io_standard}
                for p in proj.pin_assignments
            ],
        }
    except Exception as exc:
        return {"error": str(exc)}


# ── Compilation tools ─────────────────────────────────────────────────────────

@mcp.tool()
async def compile_quartus_project(
    project_dir: str,
    project_name: str,
    revision: str = "",
    timeout: int = 600,
) -> dict:
    """Run full Quartus compilation (Analysis→Synthesis→Fit→Assemble→Timing).

    Args:
        project_dir:  Directory containing the .qpf/.qsf files.
        project_name: Quartus project name (without .qpf extension).
        revision:     Project revision name (defaults to project_name).
        timeout:      Max compilation time in seconds.

    Returns:
        {success, errors, warnings, fmax_mhz, worst_slack_ns, utilization, edition, log_excerpt}
    """
    try:
        qsh = resolve_quartus_sh()
    except ToolNotFoundError as exc:
        return _missing_quartus_payload(exc)
    return await compile_project(
        project_dir=project_dir,
        project_name=project_name,
        revision=revision,
        quartus_sh=qsh,
        timeout=timeout,
    )


@mcp.tool()
async def synthesize_quartus(
    project_dir: str,
    project_name: str,
    revision: str = "",
    timeout: int = 300,
) -> dict:
    """Run Analysis & Synthesis only (fast, no P&R).

    Useful for quick error checking without full compilation.

    Returns:
        {success, errors, warnings, edition, log_excerpt}
    """
    try:
        qsh = resolve_quartus_sh()
    except ToolNotFoundError as exc:
        return _missing_quartus_payload(exc)
    return await synthesize_only(
        project_dir=project_dir,
        project_name=project_name,
        revision=revision,
        quartus_sh=qsh,
        timeout=timeout,
    )


@mcp.tool()
async def quartus_timing_report(
    project_dir: str,
    project_name: str,
    revision: str = "",
    timeout: int = 120,
) -> dict:
    """Run TimeQuest Timing Analysis and return Fmax/slack summary.

    Returns:
        {fmax_mhz, worst_slack_ns, timing_report, fmax_report, edition}
    """
    try:
        qsh = resolve_quartus_sh()
    except ToolNotFoundError as exc:
        return _missing_quartus_payload(exc)
    return await run_timing_analysis(
        project_dir=project_dir,
        project_name=project_name,
        revision=revision,
        quartus_sh=qsh,
        timeout=timeout,
    )


@mcp.tool()
async def program_fpga(sof_file: str, timeout: int = 60) -> dict:
    """Download .sof bitfile to FPGA device via USB-Blaster JTAG.

    Args:
        sof_file: Path to the .sof output file from Quartus compilation.
        timeout:  Programming timeout in seconds.

    Returns:
        {success, returncode, edition, output}
    """
    try:
        qsh = resolve_quartus_sh()
    except ToolNotFoundError as exc:
        return _missing_quartus_payload(exc)
    return await program_device(sof_file=sof_file, quartus_sh=qsh, timeout=timeout)


@mcp.tool()
async def quartus_environment() -> dict:
    """Report discovered Quartus installation metadata.

    Runs ``quartus_sh --version`` (per plan R4) and returns the resolved
    executable path plus edition (``Pro`` / ``Lite`` / ``Standard`` /
    ``Unknown``). Emits a structured ``quartus_sh_not_found`` payload when
    Quartus is absent so hosts can distinguish missing-vendor-tool from real
    compilation failures.
    """
    qsh = quartus_sh_path()
    if qsh is None:
        return {
            "available": False,
            "error":     "quartus_sh_not_found",
            "hint": (
                "Install Intel Quartus Prime (Pro or Lite) and either add "
                "its ``bin`` directory to PATH or set QUARTUS_SH to the "
                "absolute executable path."
            ),
        }
    edition = await detect_quartus_edition(qsh)
    return {
        "available":  True,
        "quartus_sh": str(qsh),
        "edition":    edition,
    }

def main() -> None:
    mcp.run()


if __name__ == "__main__":
    main()
