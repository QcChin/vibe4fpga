"""Tier-2 tests for Vivado timing-report parsing and report selection."""

from __future__ import annotations

import os

from eda_bridge_mcp.server import get_timing_report
from eda_bridge_mcp.vivado import parse_timing_report

VIVADO_SUMMARY = """\
------------------------------------------------------------------------------------------------
| Design Timing Summary
| ---------------------
------------------------------------------------------------------------------------------------

    WNS(ns)      TNS(ns)  TNS Failing Endpoints  TNS Total Endpoints      WHS(ns)      THS(ns)
    -------      -------  ---------------------  -------------------      -------      -------
     -0.412       -3.170                     12                  845        0.051        0.000
"""


def test_parse_vivado_table_layout():
    assert parse_timing_report(VIVADO_SUMMARY) == {"wns": -0.412, "tns": -3.17}


def test_parse_inline_layout():
    res = parse_timing_report("WNS(ns) 1.250 TNS(ns) 0.000")
    assert res == {"wns": 1.25, "tns": 0.0}


def test_parse_unrecognised_returns_none():
    assert parse_timing_report("nothing here") == {"wns": None, "tns": None}


async def test_get_timing_report_picks_newest(tmp_path):
    # Old report sorts first by path, so path order alone would pick it.
    old = tmp_path / "a" / "timing.rpt"
    new = tmp_path / "z" / "timing_impl.rpt"
    old.parent.mkdir()
    new.parent.mkdir()
    old.write_text("WNS(ns) 9.000 TNS(ns) 0.000")
    new.write_text(VIVADO_SUMMARY)
    os.utime(old, (1_000, 1_000))
    os.utime(new, (2_000, 2_000))

    res = await get_timing_report(str(tmp_path))
    assert res["wns"] == -0.412
    assert res["report_path"].endswith("timing_impl.rpt")


async def test_get_timing_report_missing(tmp_path):
    res = await get_timing_report(str(tmp_path))
    assert res["wns"] is None and "error" in res
