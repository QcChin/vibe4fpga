"""Yosys synthesis wrapper.

Supports:
  - Generic synthesis (synth)
  - iCE40 target (synth_ice40 → iCE40LP/HX/UP)
  - ECP5 target   (synth_ecp5 → Lattice ECP5)
  - Formal preparation (prep → write_smt2)

All subprocess invocations and scratch paths flow through
``vibe4fpga_platform`` so the MCP behaves identically on macOS and Windows.
"""

from __future__ import annotations

import re
from pathlib import Path

from vibe4fpga_platform import (
    ProcessTimeoutError,
    ToolNotFoundError,
    find_tool,
    run,
    scratch_dir,
)

# ── Script templates ──────────────────────────────────────────────────────────

_SYNTH_ICE40 = """\
# Yosys iCE40 synthesis
read_verilog {read_flags} {source_files}
synth_ice40 -top {top_module} -json {output_json} {extra_flags}
"""

_SYNTH_ECP5 = """\
# Yosys ECP5 synthesis
read_verilog {read_flags} {source_files}
synth_ecp5 -top {top_module} -json {output_json} {extra_flags}
"""

_SYNTH_GENERIC = """\
# Yosys generic synthesis
read_verilog {read_flags} {source_files}
synth -top {top_module}
write_json {output_json}
"""

_FORMAL_PREP = """\
# Yosys formal verification preparation
read_verilog -sv {source_files}
prep -top {top_module}
write_smt2 -wires {output_smt2}
"""

# Targets mapping → script template
_SYNTH_SCRIPTS = {
    "ice40":   _SYNTH_ICE40,
    "ecp5":    _SYNTH_ECP5,
    "generic": _SYNTH_GENERIC,
}


# ── Parsing ───────────────────────────────────────────────────────────────────

# Yosys prints errors either bare (``ERROR: ...``) or prefixed with the
# source location (``file.v:10: ERROR: ...``); warnings are ``Warning:``.
_ERROR_RE   = re.compile(r"^(?:\S+:\d+:\s*)?ERROR:\s+(.+)", re.MULTILINE)
_WARNING_RE = re.compile(r"^(?:\S+:\d+:\s*)?Warning:\s+(.+)", re.MULTILINE | re.IGNORECASE)
# ``stat`` cell rows: ``       12   SB_LUT4`` (current) or ``SB_LUT4  12`` (old).
_CELL_ROW_RE = re.compile(r"^\s+(\d+)\s+(\$?[A-Za-z_][\w$]*)\s*$", re.MULTILINE)
_CELL_ROW_OLD_RE = re.compile(r"^\s+(\$?[A-Za-z_][\w$]*)\s+(\d+)\s*$", re.MULTILINE)
_COUNT_RE = re.compile(r"^\s+(\d+)\s+(wires|cells|submodules)\s*$", re.MULTILINE)
_OLD_COUNT_RE = re.compile(r"Number of (wires|cells):\s+(\d+)")

_LUT_PREFIXES  = ("SB_LUT4", "LUT4", "TRELLIS_SLICE", "$lut")
_FF_PREFIXES   = ("SB_DFF", "TRELLIS_FF", "$_DFF", "$_SDFF", "$_DLATCH", "$dff", "$adff", "$sdff", "FD")
_BRAM_PREFIXES = ("SB_RAM", "DP16KD", "PDPW16KD", "$mem")
_SKIP_NAMES = {"wires", "wire", "bits", "ports", "port", "cells", "submodules",
               "public", "memories", "processes"}


def _last_stat_block(text: str) -> str:
    """Return the final ``=== <top> ===`` stat block (post-synthesis numbers)."""
    idx = text.rfind("Printing statistics")
    block = text[idx:] if idx >= 0 else text
    end = block.find("=== design hierarchy ===")
    return block[:end] if end > 0 else block


def _cell_histogram(stat: str) -> dict[str, int]:
    hist: dict[str, int] = {}
    for m in _CELL_ROW_RE.finditer(stat):
        name = m.group(2)
        if name in _SKIP_NAMES:
            continue
        hist[name] = hist.get(name, 0) + int(m.group(1))
    if not hist:
        for m in _CELL_ROW_OLD_RE.finditer(stat):
            name = m.group(1)
            if name in _SKIP_NAMES:
                continue
            hist[name] = hist.get(name, 0) + int(m.group(2))
    return hist


def _sum_prefix(hist: dict[str, int], prefixes: tuple[str, ...]) -> int | None:
    total = sum(n for name, n in hist.items() if name.startswith(prefixes))
    return total if any(name.startswith(prefixes) for name in hist) else None


def _parse_yosys_output(stdout: str, stderr: str, returncode: int = 0) -> dict:
    text = stdout + "\n" + stderr
    errors   = [m.group(1).strip() for m in _ERROR_RE.finditer(text)]
    warnings = [m.group(1).strip() for m in _WARNING_RE.finditer(text)]
    if returncode != 0 and not errors:
        tail = text.strip().splitlines()[-1:] or ["yosys exited non-zero"]
        errors = [f"yosys exited with code {returncode}: {tail[0]}"]

    stat = _last_stat_block(text)
    hist = _cell_histogram(stat)
    counts = {m.group(2): int(m.group(1)) for m in _COUNT_RE.finditer(stat)}
    for m in _OLD_COUNT_RE.finditer(stat):
        counts[m.group(1)] = int(m.group(2))
    total = counts.get("cells", counts.get("submodules"))
    if total is None and hist:
        total = sum(hist.values())

    return {
        "success":  returncode == 0 and not errors,
        "errors":   errors,
        "warnings": warnings[:20],    # cap to avoid context explosion
        "cells": {
            "lut":   _sum_prefix(hist, _LUT_PREFIXES),
            "ff":    _sum_prefix(hist, _FF_PREFIXES),
            "bram":  _sum_prefix(hist, _BRAM_PREFIXES),
            "wires": counts.get("wires"),
            "total": total,
        },
        "cell_types": hist,
    }


# ── Yosys runner ──────────────────────────────────────────────────────────────

async def _run_yosys(script: str, work_dir: Path, timeout: int = 120) -> tuple[str, str, int]:
    """Execute yosys with an inline script. Returns (stdout, stderr, returncode)."""
    yosys_bin = find_tool("yosys", env_var="YOSYS_PATH")
    if yosys_bin is None:
        return (
            "",
            "yosys not found. Install via `brew install yosys` (macOS) or "
            "scoop install yosys / oss-cad-suite (Windows).",
            -1,
        )

    script_path = work_dir / "yosys_script.ys"
    script_path.write_text(script, encoding="utf-8")

    try:
        completed = await run(
            [yosys_bin, "-s", script_path],
            cwd=work_dir,
            timeout=timeout,
        )
    except ProcessTimeoutError:
        return "", f"Yosys timed out after {timeout}s", -1
    except ToolNotFoundError as exc:
        return "", str(exc), -1
    finally:
        script_path.unlink(missing_ok=True)

    return completed.stdout_text(), completed.stderr_text(), completed.returncode


async def synthesize(
    source_files: list[str],
    top_module: str,
    target: str = "ice40",
    work_dir: str | None = None,
    sv_mode: bool = True,
    extra_flags: str = "",
    timeout: int = 120,
) -> dict:
    """Run Yosys synthesis.

    Args:
        source_files: List of Verilog/SystemVerilog source paths.
        top_module:   Top-level module name.
        target:       Synthesis target: "ice40" | "ecp5" | "generic".
        work_dir:     Working directory for output files (scratch dir if None).
        sv_mode:      Pass -sv flag to read_verilog for SystemVerilog.
        extra_flags:  Additional flags for synth_* command.
        timeout:      Synthesis timeout in seconds.

    Returns:
        {success, errors, warnings, cells, output_json}
    """
    wd: Path = Path(work_dir) if work_dir else scratch_dir("yosys_synth_")
    wd.mkdir(parents=True, exist_ok=True)
    output_json = wd / f"{top_module}_synth.json"
    read_flags = "-sv" if sv_mode else ""
    # Yosys runs with cwd=work dir, so relative inputs must be absolute.
    sources = " ".join(f'"{Path(f).resolve().as_posix()}"' for f in source_files)

    template = _SYNTH_SCRIPTS.get(target, _SYNTH_GENERIC)
    script = template.format(
        read_flags=read_flags,
        source_files=sources,
        top_module=top_module,
        output_json=str(output_json),
        extra_flags=extra_flags,
    )

    stdout, stderr, rc = await _run_yosys(script, wd, timeout)
    result = _parse_yosys_output(stdout, stderr, rc)
    result["returncode"] = rc
    result["output_json"] = str(output_json) if output_json.exists() else None
    result["log_excerpt"] = (stdout + stderr)[-2000:]
    return result


async def prepare_formal(
    source_files: list[str],
    top_module: str,
    work_dir: str | None = None,
    timeout: int = 60,
) -> dict:
    """Prepare SMT2 file for formal verification (SymbiYosys input).

    Returns:
        {success, errors, output_smt2}
    """
    wd: Path = Path(work_dir) if work_dir else scratch_dir("yosys_formal_")
    wd.mkdir(parents=True, exist_ok=True)
    output_smt2 = wd / f"{top_module}.smt2"
    # Yosys runs with cwd=work dir, so relative inputs must be absolute.
    sources = " ".join(f'"{Path(f).resolve().as_posix()}"' for f in source_files)

    script = _FORMAL_PREP.format(
        source_files=sources,
        top_module=top_module,
        output_smt2=str(output_smt2),
    )

    stdout, stderr, rc = await _run_yosys(script, wd, timeout)
    result = _parse_yosys_output(stdout, stderr, rc)
    result["returncode"] = rc
    result["output_smt2"] = str(output_smt2) if output_smt2.exists() else None
    return result
