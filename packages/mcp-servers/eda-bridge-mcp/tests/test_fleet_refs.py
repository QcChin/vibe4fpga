"""Fleet-level check: every ``<mcp>.<tool>`` ref in any skill.yaml is real.

The generator is YAML-only, so it can only verify that the referenced MCP
exists. This test spawns each referenced server and lists its tools.
Python MCPs are launched from their own package via ``uv run``; the Rust MCP
is skipped unless ``waveform-mcp-rs`` is on PATH.
"""

from __future__ import annotations

import shutil
from pathlib import Path

import pytest
import yaml
from vibe4fpga_mcp_testkit import stdio_server_spawn

_MCP_ROOT = Path(__file__).resolve().parents[2]


def _cross_refs() -> dict[str, set[str]]:
    refs: dict[str, set[str]] = {}
    for manifest in sorted(_MCP_ROOT.glob("*/skill.yaml")):
        payload = yaml.safe_load(manifest.read_text(encoding="utf-8")) or {}
        for skill in payload.get("skills") or []:
            for t in skill.get("tools", []):
                if "." in t:
                    mcp, tool = t.split(".", 1)
                    refs.setdefault(mcp, set()).add(tool)
    return refs


def _command(mcp: str) -> list[str] | None:
    if (_MCP_ROOT / mcp / "Cargo.toml").exists():
        return [mcp] if shutil.which(mcp) else None
    uv = shutil.which("uv")
    if uv is None:
        return None
    return [uv, "run", "--quiet", "--directory", str(_MCP_ROOT / mcp), mcp]


def test_refs_name_existing_mcps() -> None:
    known = {p.parent.name for p in _MCP_ROOT.glob("*/skill.yaml")}
    unknown = set(_cross_refs()) - known
    assert not unknown, f"skill.yaml refs unknown MCPs: {unknown}"


@pytest.mark.asyncio
@pytest.mark.parametrize("mcp", sorted(_cross_refs()))
async def test_referenced_tools_exist(mcp: str) -> None:
    cmd = _command(mcp)
    if cmd is None:
        pytest.skip(f"{mcp} not launchable here (binary not built / uv missing)")
    async with stdio_server_spawn(cmd) as client:
        live = set(await client.list_tools_names())
    missing = _cross_refs()[mcp] - live
    assert not missing, f"{mcp} does not expose: {missing}"
