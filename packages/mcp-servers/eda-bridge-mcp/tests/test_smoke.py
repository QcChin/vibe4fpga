"""Tier 1 smoke tests — stdio handshake + list_tools.

Verifies the server starts, completes the MCP initialize handshake, and
exposes the deterministic tool set this MCP promises. No Vivado / Icarus /
Verilator subprocesses are launched — the handshake only enumerates the
FastMCP tool registry.
"""

from __future__ import annotations

import pytest
from vibe4fpga_mcp_testkit import stdio_server_spawn

pytestmark = pytest.mark.asyncio


EXPECTED_TOOLS = {
    # lint / checks / sim / scoring
    "run_lint", "check_rtl", "run_simulation", "score_verification",
    # Vivado
    "run_synthesis", "get_timing_report", "classify_errors",
    # Yosys / nextpnr
    "synthesize_ice40", "synthesize_ecp5", "synthesize_generic",
    "prepare_formal_verification", "pnr_ice40", "pnr_ecp5", "pack_ice40_bitstream",
    # Quartus
    "read_qsf", "create_qsf", "add_hdl_file", "assign_pin",
    "compile_quartus_project", "synthesize_quartus", "quartus_timing_report",
    "program_fpga", "quartus_environment",
}


async def test_handshake() -> None:
    """Initialize completes and server identifies itself as eda-bridge-mcp."""
    async with stdio_server_spawn("eda-bridge-mcp") as client:
        assert client.server_name == "eda-bridge-mcp"


async def test_list_tools_covers_expected_set() -> None:
    """Every subprocess-gateway tool is registered, with no LLM tools."""
    async with stdio_server_spawn("eda-bridge-mcp") as client:
        names = set(await client.list_tools_names())
        missing = EXPECTED_TOOLS - names
        assert not missing, f"Missing tools: {missing}"
        assert names == EXPECTED_TOOLS, f"Unexpected tools: {names - EXPECTED_TOOLS}"
