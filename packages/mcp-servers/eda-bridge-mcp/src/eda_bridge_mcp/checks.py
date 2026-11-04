"""Deterministic RTL structural checks (replaces the old LLM ``review_rtl``).

Two tools look at the design from different angles:

* ``verilator --lint-only -Wall`` — per-statement checks (latch, width,
  blocking/non-blocking mix, undriven, combinational ordering).
* ``yosys proc; check`` — netlist-level checks after elaboration (inferred
  latches, multiple drivers, undriven wires, logic loops).

Findings from both are normalised to ``{tool, severity, category, rule, file,
line, message}``. Anything a tool cannot prove (CDC intent, spec
conformance) is left to the agent host, which reads the RTL itself.
"""

from __future__ import annotations

import asyncio
import re
from pathlib import Path

from vibe4fpga_platform import ProcessTimeoutError, find_tool, run, scratch_dir

from .lint import run_verilator_lint

_YOSYS_WARN_RE = re.compile(r"^Warning:\s+(.+)$", re.MULTILINE)
_YOSYS_ERR_RE = re.compile(r"^ERROR:\s+(.+)$", re.MULTILINE)
_SRC_RE = re.compile(r"([\w./\\-]+\.s?v):(\d+)")

_YOSYS_CATEGORIES = [
    ("latch inferred",              "latch"),
    ("multiple conflicting drivers", "multi_driver"),
    ("has no driver",               "undriven"),
    ("found logic loop",            "comb_loop"),
    ("logic loop",                  "comb_loop"),
    ("is used but has no driver",   "undriven"),
]


def _yosys_category(message: str) -> str:
    low = message.lower()
    for needle, cat in _YOSYS_CATEGORIES:
        if needle in low:
            return cat
    return "other"


def parse_yosys_check(log: str) -> list[dict]:
    """Parse ``yosys proc; check`` log output into findings."""
    findings: list[dict] = []
    for m in _YOSYS_ERR_RE.finditer(log):
        msg = m.group(1).strip()
        findings.append(_yosys_finding("error", msg))
    for m in _YOSYS_WARN_RE.finditer(log):
        msg = m.group(1).strip()
        findings.append(_yosys_finding("warning", msg))
    return findings


def _yosys_finding(severity: str, msg: str) -> dict:
    src = _SRC_RE.search(msg)
    return {
        "tool":     "yosys",
        "severity": severity,
        "rule":     None,
        "category": _yosys_category(msg) if severity == "warning" else "syntax",
        "file":     src.group(1) if src else None,
        "line":     int(src.group(2)) if src else None,
        "message":  msg,
    }


async def run_yosys_check(files: list[str], top_module: str | None) -> list[dict]:
    yosys = find_tool("yosys", env_var="YOSYS_PATH")
    if yosys is None:
        return [{
            "tool": "yosys", "severity": "info", "category": "tool_missing",
            "rule": None, "file": None, "line": None,
            "message": "yosys not found in PATH — skipping netlist checks",
        }]
    wd = scratch_dir("yosys_check_")
    # Yosys runs with cwd=scratch dir, so relative inputs must be absolute.
    reads = "\n".join(
        f'read_verilog -sv "{Path(f).resolve().as_posix()}"' for f in files
    )
    top = f"-top {top_module}" if top_module else "-auto-top"
    script = wd / "check.ys"
    script.write_text(
        f"{reads}\nhierarchy -check {top}\nproc\nflatten\nopt_clean\ncheck -assert\n",
        encoding="utf-8",
    )
    try:
        res = await run([yosys, "-s", script], cwd=wd, timeout=120)
    except ProcessTimeoutError as exc:
        return [{
            "tool": "yosys", "severity": "error", "category": "timeout",
            "rule": None, "file": None, "line": None,
            "message": f"yosys timed out after {exc.timeout}s",
        }]
    log = res.stdout_text() + "\n" + res.stderr_text()
    findings = parse_yosys_check(log)
    # `check -assert` turns check warnings into a final ERROR summarising
    # them; drop that duplicate when the individual warnings are present.
    if any(f["severity"] == "warning" for f in findings):
        findings = [
            f for f in findings
            if not (f["severity"] == "error" and "check pass" in f["message"].lower())
            and not (f["severity"] == "error" and "found and reported" in f["message"])
        ]
    return findings


async def check_rtl(files: list[str], top_module: str | None = None) -> dict:
    """Run Verilator lint and Yosys netlist checks in parallel and merge them."""
    verilator_findings, yosys_findings = await asyncio.gather(
        run_verilator_lint(files),
        run_yosys_check(files, top_module),
    )
    findings = [*verilator_findings, *yosys_findings]
    by_category: dict[str, int] = {}
    for f in findings:
        if f.get("severity") in ("error", "warning"):
            cat = f.get("category") or "other"
            by_category[cat] = by_category.get(cat, 0) + 1
    tools_missing = [
        f["tool"] for f in findings if f.get("category") == "tool_missing"
        or "not found in PATH" in f.get("message", "")
    ]
    return {
        "findings":      findings,
        "error_count":   sum(1 for f in findings if f.get("severity") == "error"),
        "warning_count": sum(1 for f in findings if f.get("severity") == "warning"),
        "by_category":   by_category,
        "tools_missing": sorted(set(tools_missing)),
    }
