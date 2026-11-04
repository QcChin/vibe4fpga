"""Tier 2 pure-logic unit tests for the scanner.

No LLM calls, no MCP handshake — exercises the Verilog scanner end-to-end
against a minimal fixture project in a scratch directory.
"""

from __future__ import annotations

from pathlib import Path

import pytest
from vibe4fpga_platform import scratch_dir

from fpga_project_mcp.scanner import (
    analyze_naming_conventions,
    build_hierarchy,
    scan,
    search_signal,
)


@pytest.fixture
def tiny_project(tmp_path_factory: pytest.TempPathFactory) -> Path:
    """Spin up a two-module Verilog project for scanner tests.

    Uses :func:`vibe4fpga_platform.scratch_dir` instead of pytest's
    ``tmp_path`` to also smoke-test the platform helper on Windows CI.
    """
    root = scratch_dir("fpga_project_mcp_test_")

    (root / "top.v").write_text(
        """
        module top (
            input  wire clk,
            input  wire rst_n,
            input  wire [7:0] data_in,
            output wire [7:0] data_out
        );
            wire [7:0] stage_q;

            sub_counter u_counter (
                .clk   (clk),
                .rst_n (rst_n),
                .q     (stage_q)
            );

            assign data_out = data_in ^ stage_q;
        endmodule
        """,
        encoding="utf-8",
    )
    (root / "sub_counter.v").write_text(
        """
        module sub_counter (
            input  wire clk,
            input  wire rst_n,
            output reg  [7:0] q
        );
            always @(posedge clk or negedge rst_n) begin
                if (!rst_n) q <= 8'b0;
                else        q <= q + 1'b1;
            end
        endmodule
        """,
        encoding="utf-8",
    )
    return root


def test_scan_finds_both_modules(tiny_project: Path) -> None:
    result = scan(str(tiny_project))
    assert "top" in result.modules
    assert "sub_counter" in result.modules
    assert result.modules["top"].instantiates == ["sub_counter"]


def test_hierarchy_picks_top(tiny_project: Path) -> None:
    result = scan(str(tiny_project))
    hierarchy = build_hierarchy(result, top_module=None)
    assert hierarchy["roots"] == ["top"]
    top_tree = hierarchy["trees"][0]
    assert top_tree["name"] == "top"
    children = {c["name"] for c in top_tree.get("children", [])}
    assert "sub_counter" in children


def test_search_signal_hits(tiny_project: Path) -> None:
    result = scan(str(tiny_project))
    hits   = search_signal(result, "rst_n")
    # rst_n appears in both top.v and sub_counter.v.
    files = {Path(h["file"]).name for h in hits}
    assert {"top.v", "sub_counter.v"} <= files


def test_naming_conventions_confidence_filter(tiny_project: Path) -> None:
    result = scan(str(tiny_project))
    conv   = analyze_naming_conventions(result)
    # Implementation detail: only conventions with confidence > 0.70 are returned.
    for key, payload in conv.items():
        assert payload["confidence"] > 0.70, f"{key} leaked below threshold: {payload}"


# ── pyslang-specific cases ────────────────────────────────────────────────────

def _write(root: Path, name: str, text: str) -> None:
    (root / name).write_text(text, encoding="utf-8")


def test_ports_extracted(tiny_project: Path) -> None:
    ports = scan(str(tiny_project)).modules["top"].ports
    assert {"name": "data_in", "direction": "input", "width_text": "[7:0]"} in ports
    assert {"name": "data_out", "direction": "output", "width_text": "[7:0]"} in ports
    assert [p["name"] for p in ports] == ["clk", "rst_n", "data_in", "data_out"]


def test_ansi_port_inherits_direction(tmp_path: Path) -> None:
    _write(
        tmp_path, "m.sv",
        "module m(input logic [3:0] a, b, output logic y); endmodule\n",
    )
    ports = scan(str(tmp_path)).modules["m"].ports
    assert ports[1] == {"name": "b", "direction": "input", "width_text": "[3:0]"}
    assert ports[2]["direction"] == "output"


def test_non_ansi_ports(tmp_path: Path) -> None:
    _write(
        tmp_path, "m.v",
        "module m(a, y);\n  input [3:0] a;\n  output y;\n  wire t;\nendmodule\n",
    )
    info = scan(str(tmp_path)).modules["m"]
    assert info.ports == [
        {"name": "a", "direction": "input", "width_text": "[3:0]"},
        {"name": "y", "direction": "output", "width_text": ""},
    ]
    assert "t" in info.signals


def test_generate_block_instances(tmp_path: Path) -> None:
    _write(tmp_path, "leaf.v", "module leaf(input clk); endmodule\n")
    _write(tmp_path, "top.v", """
module top(input clk);
  genvar i;
  generate
    for (i = 0; i < 4; i = i + 1) begin : g_lanes
      leaf u_leaf (.clk(clk));
    end
  endgenerate
endmodule
""")
    assert scan(str(tmp_path)).modules["top"].instantiates == ["leaf"]


def test_parameterised_instance(tmp_path: Path) -> None:
    _write(
        tmp_path, "fifo.sv",
        "module fifo #(parameter W = 8, D = 4)(input clk); endmodule\n",
    )
    _write(tmp_path, "top.sv", """
module top(input clk);
  fifo #(.W(16), .D((1 << 3) - 1)) u_fifo (.clk(clk));
  fifo #(32) u_fifo2 (.clk(clk));
endmodule
""")
    result = scan(str(tmp_path))
    assert result.modules["top"].instantiates == ["fifo"]
    assert build_hierarchy(result)["roots"] == ["top"]


def test_ifdef_and_define(tmp_path: Path) -> None:
    _write(tmp_path, "a.v", "module a(input clk); endmodule\n")
    _write(tmp_path, "b.v", "module b(input clk); endmodule\n")
    _write(tmp_path, "top.v", """
`define DATA_W 12
module top(input clk, input [`DATA_W-1:0] d);
`ifdef USE_B
  b u_b (.clk(clk));
`else
  a u_a (.clk(clk));
`endif
endmodule
""")
    info = scan(str(tmp_path)).modules["top"]
    assert info.instantiates == ["a"]
    assert info.ports[1]["width_text"] == "[12-1:0]"


def test_include_header_resolves(tmp_path: Path) -> None:
    inc = tmp_path / "include"
    inc.mkdir()
    _write(inc, "defs.vh", "`define W 4\n")
    _write(
        tmp_path, "m.v",
        '`include "defs.vh"\nmodule m(input [`W-1:0] a); endmodule\n',
    )
    result = scan(str(tmp_path))
    assert result.modules["m"].ports[0]["width_text"] == "[4-1:0]"
    assert result.parse_errors == []
    assert result.warnings == []


def test_interface_and_package_not_modules(tmp_path: Path) -> None:
    _write(tmp_path, "defs.sv", """
package bus_pkg;
  typedef logic [7:0] byte_t;
endpackage
interface bus_if(input logic clk);
  logic valid;
  modport src(output valid);
endinterface
""")
    _write(tmp_path, "top.sv", """
module top(input logic clk);
  bus_if u_bus (.clk(clk));
endmodule
""")
    result = scan(str(tmp_path))
    assert set(result.modules) == {"top"}
    assert result.modules["top"].instantiates == []


def test_multiple_modules_per_file(tmp_path: Path) -> None:
    _write(tmp_path, "all.v", """
module leaf_a(input clk); endmodule
module leaf_b(input clk); endmodule
module mid(input clk);
  leaf_b u_b (.clk(clk));
endmodule
module top(input clk);
  mid    u_mid (.clk(clk));
  leaf_a u_a   (.clk(clk));
endmodule
""")
    mods = scan(str(tmp_path)).modules
    assert mods["top"].instantiates == ["mid", "leaf_a"]
    assert mods["mid"].instantiates == ["leaf_b"]
    assert mods["leaf_a"].instantiates == []
    assert mods["mid"].line == 4


def test_syntax_error_file_skipped(tmp_path: Path) -> None:
    _write(tmp_path, "good.v", "module good(input clk); endmodule\n")
    _write(tmp_path, "bad.v", "module bad(\n  input clk\n  output y;\n")
    result = scan(str(tmp_path))
    assert set(result.modules) == {"good"}
    assert len(result.parse_errors) == 1
    err = result.parse_errors[0]
    assert err["file"].endswith("bad.v")
    assert err["errors"] and "error" in err["errors"][0]


def test_vhdl_not_scanned(tmp_path: Path) -> None:
    _write(tmp_path, "e.vhd", "entity e is end entity;\n")
    _write(tmp_path, "m.v", "module m; endmodule\n")
    result = scan(str(tmp_path))
    assert result.file_count == 1
    assert set(result.modules) == {"m"}


def test_to_dict_includes_ports_and_errors(tiny_project: Path) -> None:
    from fpga_project_mcp.scanner import to_dict

    d = to_dict(scan(str(tiny_project)))
    assert d["modules"]["top"]["ports"][0]["name"] == "clk"
    assert d["parse_errors"] == []
