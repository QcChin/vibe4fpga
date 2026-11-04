"""Deprecated: vibe4fpga-verify-mcp was merged into eda-bridge-mcp in vibe4fpga v0.4.0."""

from __future__ import annotations

import sys

__version__ = "0.4.0"

MESSAGE = (
    "vibe4fpga-verify-mcp is deprecated: it was merged into eda-bridge-mcp in vibe4fpga v0.4.0.\n"
    "  uv tool uninstall vibe4fpga-verify-mcp\n"
    "  uv tool install eda-bridge-mcp\n"
    "Then replace the 'verify-mcp' server entry in your agent host config with "
    "'eda-bridge-mcp'.\n"
)


def main() -> None:
    sys.stderr.write(MESSAGE)
    raise SystemExit(1)
