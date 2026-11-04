"""Deterministic report parsers for ``score_verification``.

Each parser turns a raw tool report (lint / simulation / formal / synthesis)
into counts that :func:`eda_bridge_mcp.verify.scorer.compute_score` consumes.
No LLM calls: spec-compliance judgement and the narrative write-up are the
agent host's job, using the structured result this module returns.
"""

from __future__ import annotations

import re

from .scorer import compute_score

# ── Stage 1 — Lint ───────────────────────────────────────────────────────────

_LINT_ERROR_PATTERNS = [
    re.compile(r"^\s*%?Error[:\- ]",     re.IGNORECASE),
    re.compile(r"\berror\s*:",           re.IGNORECASE),
]
_LINT_WARNING_PATTERNS = [
    re.compile(r"^\s*%?Warning[:\- ]",   re.IGNORECASE),
    re.compile(r"\bwarning\s*:",         re.IGNORECASE),
]


def parse_lint_report(lint_report: str | None) -> dict:
    """Deterministic lint-report summariser.

    Accepts output from Verilator / Icarus / Verible / SpyGlass. Counts
    unique lines that match ``error``/``warning`` markers. Returns a dict with
    ``error_count``, ``warning_count``, and a ``summary``.
    """
    if not lint_report:
        return {"error_count": 0, "warning_count": 0, "summary": "Lint: no report supplied"}

    # Count lines, not pattern hits: a Verilator line such as
    # "%Warning-WIDTH: a.v:1: ..." matches more than one pattern.
    # Verilator's trailing "%Error: Exiting due to N warning(s)" is a summary,
    # not a finding.
    errors = warnings = 0
    for line in lint_report.splitlines():
        if "Exiting due to" in line:
            continue
        if any(p.search(line) for p in _LINT_ERROR_PATTERNS):
            errors += 1
        elif any(p.search(line) for p in _LINT_WARNING_PATTERNS):
            warnings += 1

    return {
        "error_count":   errors,
        "warning_count": warnings,
        "summary": (
            f"Lint: {errors} error(s), {warnings} warning(s)"
        ),
    }


# ── Stage 2 — Simulation ─────────────────────────────────────────────────────

_SIM_FAIL_PATTERNS = [
    re.compile(r"\bFAIL\b",            re.IGNORECASE),
    re.compile(r"\bASSERTION\s+FAILED\b", re.IGNORECASE),
    re.compile(r"\$error",             re.IGNORECASE),
    re.compile(r"\$fatal",             re.IGNORECASE),
    re.compile(r"Test\s+FAILED",       re.IGNORECASE),
]
_SIM_PASS_PATTERNS = [
    re.compile(r"\bPASS\b",            re.IGNORECASE),
    re.compile(r"All tests passed",    re.IGNORECASE),
    re.compile(r"Test\s+PASSED",       re.IGNORECASE),
]


def parse_sim_log(sim_log: str | None) -> dict:
    """Detect failed scenarios in a raw simulator log.

    Heuristic: count occurrences of FAIL / $error / $fatal / "Test FAILED" and
    compare against PASS markers. If neither side fires, we return 0 failures
    and mark the stage ``inconclusive``.
    """
    if not sim_log:
        return {
            "success":          False,
            "failed_scenarios": 0,
            "summary":          "Simulation: no log supplied",
        }

    failures = sum(len(p.findall(sim_log)) for p in _SIM_FAIL_PATTERNS)
    passes   = sum(len(p.findall(sim_log)) for p in _SIM_PASS_PATTERNS)

    if failures == 0 and passes == 0:
        return {
            "success":          False,
            "failed_scenarios": 0,
            "summary":          "Simulation: inconclusive (no PASS/FAIL markers)",
        }

    success = failures == 0 and passes > 0
    return {
        "success":          success,
        "failed_scenarios": failures,
        "summary": (
            f"Simulation: {'PASSED' if success else 'FAILED'} "
            f"({failures} failure marker(s), {passes} pass marker(s))"
        ),
    }


# ── Stage 3 — Formal ─────────────────────────────────────────────────────────

_FORMAL_FAIL_PATTERNS = [
    re.compile(r"FAIL(?:URE)?",               re.IGNORECASE),
    re.compile(r"property\s+.*\s+failed",     re.IGNORECASE),
    re.compile(r"assertion\s+.*\s+failed",    re.IGNORECASE),
]


def parse_formal_report(formal_report: str | None) -> dict:
    """Count failing properties in a SymbiYosys (sby) report."""
    if not formal_report:
        return {
            "property_failures": 0,
            "summary":           "Formal: no report supplied",
        }

    failures = sum(len(p.findall(formal_report)) for p in _FORMAL_FAIL_PATTERNS)
    return {
        "property_failures": failures,
        "summary": (
            f"Formal: {failures} property failure(s)"
            if failures else "Formal: all properties held"
        ),
    }


# ── Stage 4 — Synthesis / Timing ─────────────────────────────────────────────

_WNS_PATTERN        = re.compile(r"WNS\s*\(?ns\)?\s*[:=]?\s*(-?\d+(?:\.\d+)?)", re.IGNORECASE)
_VIOLATION_PATTERN  = re.compile(r"Slack\s*\(?VIOLATED\)?\s*:\s*(-\d+(?:\.\d+)?)",  re.IGNORECASE)


def parse_synth_report(synth_report: str | None) -> dict:
    """Extract WNS + violation count from a synthesis/timing summary."""
    if not synth_report:
        return {
            "timing":             {"wns": None},
            "timing_violations":  0,
            "summary":            "Synthesis: no report supplied",
        }

    wns_match  = _WNS_PATTERN.search(synth_report)
    wns        = float(wns_match.group(1)) if wns_match else None
    violations = len(_VIOLATION_PATTERN.findall(synth_report))
    if wns is not None and wns < 0 and violations == 0:
        violations = 1

    return {
        "timing":            {"wns": wns},
        "timing_violations": violations,
        "summary": (
            f"Synthesis: WNS={wns if wns is not None else 'n/a'} ns, "
            f"{violations} violation(s)"
        ),
    }


# ── Entry point ──────────────────────────────────────────────────────────────

def score(
    sim_log:            str | None = None,
    lint_report:        str | None = None,
    formal_report:      str | None = None,
    synth_report:       str | None = None,
    spec_check_results: list[dict] | None = None,
    coverage_pct:       float | None = None,
) -> dict:
    """Parse the supplied reports and compute a score + verdict.

    ``spec_check_results`` is an optional list of ``{clause, status}`` items
    (status ``PASS`` / ``FAIL`` / ``DECLARED``) produced by the agent host
    after reading the spec; it is scored but never generated here.
    """
    stages = {
        "lint":   parse_lint_report(lint_report),
        "sim":    parse_sim_log(sim_log),
        "formal": parse_formal_report(formal_report),
        "synth":  parse_synth_report(synth_report),
    }
    bd = compute_score(
        lint_results       = stages["lint"]   if lint_report   else None,
        sim_results        = stages["sim"]    if sim_log       else None,
        formal_results     = stages["formal"] if formal_report else None,
        synthesis_results  = stages["synth"]  if synth_report  else None,
        spec_check_results = spec_check_results,
        coverage_pct       = coverage_pct,
    ).to_dict()
    missing = [k for k, v in {
        "lint": lint_report, "sim": sim_log,
        "formal": formal_report, "synth": synth_report,
    }.items() if not v]
    verdict = bd["verdict"]
    notes = list(bd["notes"])
    # Evidence gates: a run can't PASS on missing or inconclusive evidence.
    if "lint" in missing or "sim" in missing:
        if verdict == "PASS":
            verdict = "REVIEW"
        notes.append(f"Missing stage report(s): {', '.join(missing)} → capped at REVIEW")
    if sim_log and not stages["sim"]["success"] and stages["sim"]["failed_scenarios"] == 0:
        if verdict == "PASS":
            verdict = "REVIEW"
        notes.append("Simulation inconclusive (no PASS/FAIL markers) → capped at REVIEW")
    return {
        "stages":         stages,
        "score":          bd["score"],
        "verdict":        verdict,
        "breakdown":      bd["breakdown"],
        "notes":          notes,
        "missing_stages": missing,
    }
