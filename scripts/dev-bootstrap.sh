#!/usr/bin/env bash
# vibe4fpga · developer bootstrap
#
# Run from inside a cloned repo. Installs MCPs from the local source tree
# (no PyPI, no GitHub Release roundtrips), then hands off to install.sh for
# host config merging and smoke testing.
#
# End users should NOT run this — use scripts/install.sh instead.

set -eo pipefail

REPO_ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"

if [ ! -d "$REPO_ROOT/packages/mcp-servers/fpga-project-mcp" ]; then
    echo "error: dev-bootstrap.sh must be run from a cloned vibe4fpga repo" >&2
    echo "  (expected packages/mcp-servers/ under $REPO_ROOT)" >&2
    echo "  end users: use scripts/install.sh instead" >&2
    exit 1
fi

C_RESET=$'\033[0m'; C_BOLD=$'\033[1m'; C_CYAN=$'\033[36m'
C_GREEN=$'\033[32m'; C_YELLOW=$'\033[33m'

say()  { printf "%s%s%s\n" "$C_BOLD$C_CYAN" "$*" "$C_RESET"; }
ok()   { printf "  %s✓%s %s\n" "$C_GREEN" "$C_RESET" "$*"; }
warn() { printf "  %s⚠%s %s\n" "$C_YELLOW" "$C_RESET" "$*"; }

PY_MCPS=(
    fpga-project-mcp
    eda-bridge-mcp
    instrument-mcp
    datasheet-mcp
)

# ── uv (auto-install if missing, same as install.sh) ─────────────────────────
say "[dev 1/4] uv"
if ! command -v uv >/dev/null 2>&1; then
    warn "uv not found, installing..."
    curl -LsSf https://astral.sh/uv/install.sh | sh >/dev/null 2>&1
    export PATH="$HOME/.local/bin:$HOME/.cargo/bin:$PATH"
fi
ok "uv $(uv --version | awk '{print $2}')"

# ── install Python MCPs from local source ────────────────────────────────────
say "[dev 2/4] python MCPs (local source)"
for mcp in "${PY_MCPS[@]}"; do
    pkg_dir="$REPO_ROOT/packages/mcp-servers/$mcp"
    if (cd "$pkg_dir" && uv tool install . --reinstall >/dev/null 2>&1); then
        ok "$mcp"
    else
        warn "$mcp failed; retry: (cd $pkg_dir && uv tool install .)"
    fi
done

# ── install Rust MCP from local source (needs cargo) ─────────────────────────
say "[dev 3/4] waveform-mcp-rs (cargo install --path)"
if command -v cargo >/dev/null 2>&1; then
    if cargo install --path "$REPO_ROOT/packages/mcp-servers/waveform-mcp-rs" --locked >/dev/null 2>&1; then
        ok "waveform-mcp-rs → ~/.cargo/bin/"
    else
        warn "cargo install failed; try manually"
    fi
else
    warn "cargo not found, skipping waveform-mcp-rs"
    warn "  install Rust: https://rustup.rs/"
fi

# ── hand off to install.sh for host config merge + smoke test ────────────────
say "[dev 4/4] host config + smoke"
# install.sh expects VIBE4FPGA_VERSION set; for dev we read it from the Rust
# crate version (single source of truth) and tell install.sh to load configs
# from the local tree instead of GH Release.
RUST_VER="$(grep -m1 '^version' "$REPO_ROOT/packages/mcp-servers/waveform-mcp-rs/Cargo.toml" | awk -F\" '{print $2}')"
export VIBE4FPGA_VERSION="v${RUST_VER}"
export VIBE4FPGA_CONFIGS_DIR="$REPO_ROOT/configs"

# Forward all flags through to install.sh's host + smoke phases.
exec "$REPO_ROOT/scripts/install.sh" --dev-skip-install "$@"
