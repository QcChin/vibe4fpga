"""Tier 2 tests for the deterministic score_verification entry point."""

from __future__ import annotations

from eda_bridge_mcp.verify.parsers import score


def test_all_clean_is_pass():
    res = score(
        sim_log="Test PASSED",
        lint_report="",  # empty string == not supplied
        synth_report="WNS(ns) 0.512",
    )
    # Lint missing → capped at REVIEW even though the score is 100.
    assert res["score"] == 100.0
    assert res["verdict"] == "REVIEW"
    assert "lint" in res["missing_stages"]


def test_lint_and_sim_supplied_can_pass():
    res = score(sim_log="All tests passed", lint_report="lint ok, 0 issues")
    assert res["verdict"] == "PASS"


def test_inconclusive_sim_caps_verdict():
    res = score(sim_log="$finish called at 100", lint_report="clean")
    assert res["verdict"] == "REVIEW"
    assert any("inconclusive" in n for n in res["notes"])


def test_failures_and_spec_results_deduct():
    res = score(
        sim_log="Test FAILED\nFAIL: overflow",
        lint_report="%Error: x.v:1:1: bad",
        spec_check_results=[{"clause": "c1", "status": "FAIL"}],
    )
    assert res["verdict"] == "FAIL"
    assert res["breakdown"]["spec"] == 12.0


def test_lint_lines_counted_once():
    from eda_bridge_mcp.verify.parsers import parse_lint_report

    report = (
        "%Warning-WIDTH: a.v:1:1: width\n"
        "%Warning-UNUSED: a.v:2:1: unused\n"
        "%Error: a.v:3:1: syntax error\n"
        "%Error: Exiting due to 1 error(s)\n"
        "src/b.v:4:2: warning: verible style [rule]\n"
    )
    res = parse_lint_report(report)
    assert res["error_count"] == 1
    assert res["warning_count"] == 3
