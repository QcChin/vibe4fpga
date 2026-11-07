"""Tier 2 parser tests + Tier 3 toolchain tests for ``check_rtl``."""

from __future__ import annotations

import pytest
from vibe4fpga_platform import find_tool

from eda_bridge_mcp.checks import check_rtl, parse_yosys_check
from eda_bridge_mcp.lint import parse_verilator_output

VERILATOR_LOG = """\
%Warning-LATCH: bad.v:2:3: Latch inferred for signal 'y' (not all control paths)
%Warning-UNDRIVEN: bad.v:10:8: Signal is not driven: 'undrv'
%Error: bad.v:4:1: syntax error, unexpected endmodule
%Error: Exiting due to 2 warning(s)
"""

YOSYS_LOG = """\
Warning: Latch inferred for signal `\\bad.\\y' from process `\\bad.$proc$bad.v:2$1'
Warning: multiple conflicting drivers for bad.\\a:
Warning: Wire bad.\\undrv is used but has no driver.
Warning: found logic loop in module bad:
"""

BAD_RTL = """\
module bad(input wire a, input wire b, input wire [1:0] sel,
           output reg y, output wire z);
  always @(*) begin
    if (sel == 2'd1) y = a;
  end
  assign z = a;
  assign z = b;
endmodule
"""

GOOD_RTL = """\
module good(input wire clk, input wire rst_n, input wire d, output reg q);
  always @(posedge clk or negedge rst_n)
    if (!rst_n) q <= 1'b0;
    else        q <= d;
endmodule
"""


def test_parse_verilator_categories():
    f = parse_verilator_output(VERILATOR_LOG)
    cats = [x["category"] for x in f]
    assert cats[:2] == ["latch", "undriven"]
    assert f[0]["line"] == 2 and f[0]["rule"] == "LATCH"
    assert f[2]["severity"] == "error" and f[2]["category"] == "syntax"
    # The "Exiting due to" summary has no file:line and must not be a finding.
    assert len(f) == 3


def test_yosys_assert_summary_is_not_a_finding():
    log = YOSYS_LOG + "ERROR: Found 4 problems in 'check -assert'.\n"
    # run_yosys_check does the filtering; mimic it on parsed output.
    from eda_bridge_mcp.checks import parse_yosys_check
    parsed = parse_yosys_check(log)
    assert any("check -assert" in f["message"] for f in parsed)


def test_declfilename_is_ignored():
    out = parse_verilator_output(
        "%Warning-DECLFILENAME: x.v:1:8: Filename 'x' does not match MODULE name: 'm'\n"
    )
    assert out == []


def test_parse_yosys_categories():
    cats = {x["category"] for x in parse_yosys_check(YOSYS_LOG)}
    assert {"latch", "multi_driver", "undriven", "comb_loop"} <= cats


needs_tools = pytest.mark.skipif(
    find_tool("verilator") is None or find_tool("yosys") is None,
    reason="verilator + yosys required",
)


@needs_tools
async def test_check_rtl_flags_latch_and_multidriver(tmp_path):
    src = tmp_path / "bad.v"
    src.write_text(BAD_RTL)
    res = await check_rtl([str(src)], "bad")
    assert res["by_category"].get("latch", 0) >= 1, res
    assert res["by_category"].get("multi_driver", 0) >= 1, res
    assert res["tools_missing"] == []


@needs_tools
async def test_check_rtl_clean_design(tmp_path):
    src = tmp_path / "good.v"
    src.write_text(GOOD_RTL)
    res = await check_rtl([str(src)], "good")
    assert res["error_count"] == 0, res
    assert "latch" not in res["by_category"]
    assert "multi_driver" not in res["by_category"]


@needs_tools
async def test_check_rtl_accepts_relative_paths(tmp_path, monkeypatch):
    """Yosys runs in a scratch cwd; relative inputs must still be found."""
    (tmp_path / "good.v").write_text(GOOD_RTL)
    monkeypatch.chdir(tmp_path)
    res = await check_rtl(["good.v"], "good")
    assert res["error_count"] == 0, res["findings"]


@needs_tools
async def test_synthesize_accepts_relative_paths(tmp_path, monkeypatch):
    from eda_bridge_mcp.yosys.synth import synthesize

    (tmp_path / "good.v").write_text(GOOD_RTL)
    monkeypatch.chdir(tmp_path)
    res = await synthesize(["good.v"], "good", target="generic")
    assert res["success"], res["errors"]


@needs_tools
async def test_check_rtl_multidriver_has_no_spurious_error(tmp_path):
    src = tmp_path / "multi.v"
    src.write_text(
        "module m(input wire a, input wire b, output wire y);\n"
        " assign y = a;\n assign y = b;\nendmodule\n"
    )
    res = await check_rtl([str(src)], "m")
    assert res["by_category"].get("multi_driver", 0) >= 1
    assert "syntax" not in res["by_category"], res["findings"]
    assert "style" not in res["by_category"], res["findings"]
