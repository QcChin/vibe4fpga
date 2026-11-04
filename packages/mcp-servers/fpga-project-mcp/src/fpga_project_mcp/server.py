"""fpga-project-mcp — deterministic RTL project indexing.

Exposes (no LLM, no network, no API keys):
    scan_project, get_hierarchy, search_signal_tool,
    analyze_naming_conventions_tool, get_interface_neighbors,
    find_similar_modules

Parsing is done by pyslang (see :mod:`fpga_project_mcp.scanner`). RTL
generation, review and timing advice are the host agent's job; it combines
these tools with eda-bridge-mcp lint/sim/synth results.
"""

from __future__ import annotations

import re

from mcp.server.fastmcp import FastMCP

from .scanner import (
    analyze_naming_conventions,
    build_hierarchy,
    scan,
    search_signal,
    to_dict,
)

mcp = FastMCP("fpga-project-mcp")


# ═════════════════════════════════════════════════════════════════════════════
# Project tools — pyslang-backed, no LLM.
# ═════════════════════════════════════════════════════════════════════════════

@mcp.tool()
async def scan_project(project_path: str) -> dict:
    """Scan RTL file tree and build module dependency graph.

    Args:
        project_path: Absolute path to the FPGA project root directory.

    Returns:
        JSON with file_count, module_count, and per-module details
        (file, line, signals, instantiates).
    """
    return to_dict(scan(project_path))


@mcp.tool()
async def get_hierarchy(project_path: str, top_module: str | None = None) -> dict:
    """Return module hierarchy as a nested tree JSON.

    Args:
        project_path: Absolute path to the project root.
        top_module:   Name of the top-level module (auto-detected if None).
    """
    return build_hierarchy(scan(project_path), top_module)


@mcp.tool()
async def search_signal_tool(project_path: str, signal_name: str) -> list[dict]:
    """Cross-file search for signal definitions and references.

    Returns:
        List of {file, line, text} for every occurrence of signal_name.
    """
    return search_signal(scan(project_path), signal_name)


@mcp.tool()
async def analyze_naming_conventions_tool(project_path: str) -> dict:
    """Statistical analysis of project naming conventions (confidence scoring).

    Only returns conventions where confidence > 0.70 to avoid applying
    outdated legacy patterns as mandatory standards.
    """
    return analyze_naming_conventions(scan(project_path))


@mcp.tool()
async def get_interface_neighbors(project_path: str, module_name: str) -> dict:
    """Query parent (upstream) and child (downstream) module interfaces.

    Lets the host align new port names with neighbouring modules.

    Returns:
        {
            "parents":  [{"module": str, "file": str, "line": int}],
            "children": [{"module": str, "file": str, "line": int}],
        }
    """
    result  = scan(project_path)
    modules = result.modules

    parents = [
        {"module": name, "file": info.file_path, "line": info.line}
        for name, info in modules.items()
        if module_name in info.instantiates
    ]
    children: list[dict] = []
    if module_name in modules:
        for child_name in modules[module_name].instantiates:
            if child_name in modules:
                child = modules[child_name]
                children.append({
                    "module": child_name,
                    "file":   child.file_path,
                    "line":   child.line,
                })

    return {"parents": parents, "children": children}


@mcp.tool()
async def find_similar_modules(
    project_path: str,
    description:  str,
    top_k:        int = 3,
) -> list[dict]:
    """Find modules whose name/signal tokens overlap the description keywords.

    Plain keyword overlap scoring — no embeddings.
    """
    result   = scan(project_path)
    keywords = set(description.lower().split())

    scored: list[tuple[float, dict]] = []
    for name, info in result.modules.items():
        # Candidate-word bag = module name tokens ∪ first-20 signal names (lowercased).
        candidate_words = {
            w for w in re.split(r"[_\W]+", name.lower()) if w
        } | {s.lower() for s in info.signals[:20]}
        score = len(keywords & candidate_words) / max(len(keywords), 1)
        if score > 0:
            scored.append((score, {
                "module": name,
                "file":   info.file_path,
                "line":   info.line,
                "score":  round(score, 2),
            }))

    scored.sort(key=lambda x: x[0], reverse=True)
    return [item for _, item in scored[:top_k]]


# ═════════════════════════════════════════════════════════════════════════════
# Entry point
# ═════════════════════════════════════════════════════════════════════════════

def main() -> None:
    """Console-script entry point for ``fpga-project-mcp``."""
    mcp.run()


if __name__ == "__main__":  # pragma: no cover
    main()
