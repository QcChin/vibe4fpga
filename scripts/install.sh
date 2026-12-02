#!/usr/bin/env bash
# vibe4fpga · end-user installer
#
# One-liner:
#   curl -fsSL https://github.com/QcChin/vibe4fpga/releases/latest/download/install.sh | sh
#   curl -fsSL <gitlab-project>/-/releases/permalink/latest/downloads/install.sh | sh
#
# Installs:
#   * 7 Python MCP servers from PyPI (via uv tool install)
#   * 1 Rust MCP binary from GitHub/GitLab Release (no Rust toolchain required)
#   * merges MCP config into detected agent hosts (Claude Code / Codex / OpenCode)
#
# Requires only `curl` and write access to ~/.local/bin and host configs.
# Does NOT touch shell rc files or write secrets.

set -eo pipefail

# ────────────────────────────────────────────────────────────────────────────
# Constants (VIBE4FPGA_VERSION is substituted by release.yml at tag time;
# falls back to env var when running from a checked-out source tree.)
# ────────────────────────────────────────────────────────────────────────────
VIBE4FPGA_VERSION="${VIBE4FPGA_VERSION:-__VIBE4FPGA_VERSION__}"
REPO_OWNER="QcChin"
REPO_NAME="vibe4fpga"
GH_RELEASE_BASE="https://github.com/${REPO_OWNER}/${REPO_NAME}/releases/download/${VIBE4FPGA_VERSION}"

# GitLab CI (.gitlab-ci.yml) substitutes these two; GitHub releases leave them
# as placeholders and fall back to GitHub Release assets + PyPI.
DOWNLOAD_BASE="${VIBE4FPGA_DOWNLOAD_BASE:-__VIBE4FPGA_DOWNLOAD_BASE__}"
PY_INDEX="${VIBE4FPGA_PY_INDEX:-__VIBE4FPGA_PY_INDEX__}"
case "$DOWNLOAD_BASE" in __*) DOWNLOAD_BASE="$GH_RELEASE_BASE" ;; esac
case "$PY_INDEX" in __*) PY_INDEX="" ;; esac
# Private GitLab project: a token with read_api scope.
GITLAB_TOKEN="${VIBE4FPGA_GITLAB_TOKEN:-}"

# curl wrapper: adds the GitLab token header when one is set.
dl() {
    if [ -n "$GITLAB_TOKEN" ]; then
        curl -fsSL --header "PRIVATE-TOKEN: $GITLAB_TOKEN" "$@"
    else
        curl -fsSL "$@"
    fi
}

PY_PYPI_PACKAGES=(
    fpga-project-mcp
    eda-bridge-mcp
    instrument-mcp
    datasheet-mcp
)
# Console-script names exposed on PATH.
MCP_BINARIES=(
    fpga-project-mcp eda-bridge-mcp instrument-mcp datasheet-mcp waveform-mcp-rs
)

# ────────────────────────────────────────────────────────────────────────────
# Flags
# ────────────────────────────────────────────────────────────────────────────
YES=false
FORCE=false
HOSTS_ARG=""
DEV_SKIP_INSTALL=false   # set by dev-bootstrap.sh after local install

usage() {
    cat <<EOF
vibe4fpga installer ${VIBE4FPGA_VERSION}

Usage: install.sh [options]

Options:
  --yes, -y         Skip all confirmation prompts
  --force           Overwrite existing host config entries (default: skip same-named)
  --hosts LIST      Comma-separated subset to configure: claude,codex,opencode
                    (default: auto-detect every installed host)
  -h, --help        Show this help

Env:
  VIBE4FPGA_VERSION       Override version tag (e.g. v0.3.0)
  VIBE4FPGA_CONFIGS_DIR   Load host-config snippets from this local dir
                          instead of GitHub Release (dev path)
EOF
}

while [[ $# -gt 0 ]]; do
    case $1 in
        --yes|-y) YES=true; shift ;;
        --force)  FORCE=true; shift ;;
        --hosts)  HOSTS_ARG="$2"; shift 2 ;;
        --dev-skip-install) DEV_SKIP_INSTALL=true; shift ;;
        -h|--help) usage; exit 0 ;;
        *) echo "unknown flag: $1" >&2; usage; exit 2 ;;
    esac
done

# ────────────────────────────────────────────────────────────────────────────
# Helpers
# ────────────────────────────────────────────────────────────────────────────
C_RESET=$'\033[0m'
C_BOLD=$'\033[1m'
C_CYAN=$'\033[36m'
C_GREEN=$'\033[32m'
C_YELLOW=$'\033[33m'
C_RED=$'\033[31m'

say()  { printf "%s%s%s\n" "$C_BOLD$C_CYAN" "$*" "$C_RESET"; }
ok()   { printf "  %s✓%s %s\n" "$C_GREEN" "$C_RESET" "$*"; }
warn() { printf "  %s⚠%s %s\n" "$C_YELLOW" "$C_RESET" "$*"; }
err()  { printf "%serror:%s %s\n" "$C_RED" "$C_RESET" "$*" >&2; }

ask_yn() {
    local prompt="$1" default="${2:-Y}"
    if $YES; then return 0; fi
    local hint
    case "$default" in Y) hint="[Y/n]" ;; *) hint="[y/N]" ;; esac
    printf "  %s %s " "$prompt" "$hint"
    local reply
    read -r reply </dev/tty || reply=""
    case "${reply:-$default}" in [Yy]*) return 0 ;; *) return 1 ;; esac
}

# Spawn $1 with empty stdin, wait 2s, declare healthy if still alive.
# Portable across macOS (no native `timeout`) and Linux.
smoke_one() {
    local cmd="$1"
    "$cmd" </dev/null >/dev/null 2>&1 &
    local pid=$!
    sleep 2
    if kill -0 "$pid" 2>/dev/null; then
        kill "$pid" 2>/dev/null
        wait "$pid" 2>/dev/null || true
        return 0
    fi
    return 1
}

# ────────────────────────────────────────────────────────────────────────────
# Phase 1 · banner + platform detection
# ────────────────────────────────────────────────────────────────────────────
phase_banner() {
    cat <<EOF

${C_BOLD}vibe4fpga installer · ${VIBE4FPGA_VERSION}${C_RESET}
${C_CYAN}──────────────────────────────────────────────${C_RESET}
EOF
}

PLATFORM_OS=""
PLATFORM_ARCH=""
RUST_TARGET=""
RUST_EXT=""
phase_platform() {
    say "[1/7] platform"
    local uname_s uname_m
    uname_s="$(uname -s)"
    uname_m="$(uname -m)"
    PLATFORM_OS="$uname_s"
    PLATFORM_ARCH="$uname_m"
    case "$uname_s/$uname_m" in
        Darwin/arm64)
            RUST_TARGET=aarch64-apple-darwin
            RUST_EXT=tar.gz
            ok "macOS Apple Silicon"
            ;;
        Darwin/x86_64)
            RUST_TARGET=x86_64-apple-darwin
            RUST_EXT=tar.gz
            ok "macOS Intel"
            ;;
        Linux/x86_64)
            RUST_TARGET=x86_64-unknown-linux-musl
            RUST_EXT=tar.gz
            ok "Linux x86_64"
            ;;
        Linux/aarch64|Linux/arm64)
            RUST_TARGET=aarch64-unknown-linux-musl
            RUST_EXT=tar.gz
            ok "Linux aarch64"
            ;;
        *)
            err "unsupported platform: $uname_s/$uname_m"
            exit 1
            ;;
    esac
}

# ────────────────────────────────────────────────────────────────────────────
# Phase 2 · ensure uv (and a managed Python)
# ────────────────────────────────────────────────────────────────────────────
phase_uv() {
    say "[2/7] uv + Python"
    if command -v uv >/dev/null 2>&1; then
        ok "uv $(uv --version 2>&1 | awk '{print $2}')"
    else
        warn "uv not found, installing via astral.sh installer..."
        curl -LsSf https://astral.sh/uv/install.sh | sh >/dev/null 2>&1
        export PATH="$HOME/.local/bin:$HOME/.cargo/bin:$PATH"
        if ! command -v uv >/dev/null 2>&1; then
            err "uv install failed; see https://docs.astral.sh/uv/getting-started/installation/"
            exit 1
        fi
        ok "uv $(uv --version 2>&1 | awk '{print $2}') installed"
    fi

    # Ensure a uv-managed Python 3.12 exists (mcp SDK doesn't support 3.13 yet).
    if uv python find 3.12 >/dev/null 2>&1; then
        ok "Python 3.12 already managed by uv"
    else
        warn "installing Python 3.12 via uv..."
        uv python install 3.12 >/dev/null 2>&1 || {
            err "uv python install 3.12 failed"; exit 1;
        }
        ok "Python 3.12 installed (uv-managed)"
    fi
}

# ────────────────────────────────────────────────────────────────────────────
# Phase 3 · install 7 Python MCPs from PyPI
# ────────────────────────────────────────────────────────────────────────────
phase_python_mcps() {
    say "[3/7] python MCPs (PyPI)"
    local failed=0
    local index_args=()
    if [ -n "$PY_INDEX" ]; then
        local idx="$PY_INDEX"
        # GitLab PyPI registry auth: any username + token as password.
        if [ -n "$GITLAB_TOKEN" ]; then
            idx="$(printf '%s' "$idx" | sed "s|://|://token:${GITLAB_TOKEN}@|")"
        fi
        # Searched before PyPI; deps that aren't there (mcp, pydantic...) come from PyPI.
        index_args=(--index "$idx")
    fi
    for pkg in "${PY_PYPI_PACKAGES[@]}"; do
        if uv tool install --python 3.12 "${index_args[@]}" "$pkg" --reinstall >/dev/null 2>&1; then
            ok "$pkg"
        else
            warn "$pkg failed; retry: uv tool install --python 3.12 $pkg"
            failed=$((failed+1))
        fi
    done
    if [ $failed -gt 0 ]; then
        warn "$failed package(s) failed; the host config will still try them"
    fi
}

# ────────────────────────────────────────────────────────────────────────────
# Phase 4 · download Rust MCP binary
# ────────────────────────────────────────────────────────────────────────────
phase_rust_binary() {
    say "[4/7] waveform-mcp-rs (Rust binary)"
    if [ -z "$RUST_TARGET" ]; then
        warn "skipped: no prebuilt for $PLATFORM_OS/$PLATFORM_ARCH"
        return 0
    fi

    local archive="waveform-mcp-rs-${RUST_TARGET}.${RUST_EXT}"
    local url="${DOWNLOAD_BASE}/${archive}"
    local tmp
    tmp="$(mktemp -d)"
    # shellcheck disable=SC2064
    trap "rm -rf '$tmp'" RETURN

    if ! dl -o "$tmp/$archive" "$url" 2>/dev/null; then
        warn "download failed: $url"
        warn "  (release ${VIBE4FPGA_VERSION} may not be published yet; skipping)"
        return 0
    fi

    (cd "$tmp" && tar -xzf "$archive")
    local bin
    bin="$(find "$tmp" -name 'waveform-mcp-rs' -type f -perm -u+x 2>/dev/null | head -1)"
    if [ -z "$bin" ]; then
        warn "binary not found in archive"
        return 0
    fi

    mkdir -p "$HOME/.local/bin"
    install -m 0755 "$bin" "$HOME/.local/bin/waveform-mcp-rs"
    ok "~/.local/bin/waveform-mcp-rs"
}

# ────────────────────────────────────────────────────────────────────────────
# Phase 5 · probe optional EDA tools (warn-only)
# ────────────────────────────────────────────────────────────────────────────
phase_eda_probe() {
    say "[5/7] external EDA tools (optional)"
    local tools=(vivado quartus_sh yosys verilator iverilog gtkwave)
    local found=0 total=${#tools[@]}
    for t in "${tools[@]}"; do
        if command -v "$t" >/dev/null 2>&1; then
            ok "$t"
            found=$((found+1))
        else
            warn "$t not on PATH"
        fi
    done
    printf "    %d/%d EDA tools detected; missing ones only block their own MCPs.\n" "$found" "$total"
}

# ────────────────────────────────────────────────────────────────────────────
# Phase 6 · detect + merge host configs
# ────────────────────────────────────────────────────────────────────────────
TIMESTAMP="$(date +%Y%m%d-%H%M%S)"
CLAUDE_CFG="$HOME/.claude.json"
CODEX_CFG="$HOME/.codex/config.toml"
OPENCODE_CFG="$HOME/.config/opencode/config.yaml"

# Load a config snippet either from local dir (dev path) or GH Release.
fetch_snippet() {
    local filename="$1"
    if [ -n "${VIBE4FPGA_CONFIGS_DIR:-}" ] && [ -f "$VIBE4FPGA_CONFIGS_DIR/$filename" ]; then
        cat "$VIBE4FPGA_CONFIGS_DIR/$filename"
    else
        dl "${DOWNLOAD_BASE}/${filename}"
    fi
}

merge_claude() {
    local snippet
    if ! snippet="$(fetch_snippet claude-mcp-config.json 2>/dev/null)"; then
        warn "Claude snippet fetch failed"
        return 1
    fi

    ask_yn "    Merge 8 MCP servers into ${CLAUDE_CFG/$HOME/~}?" Y || { warn "skipped"; return 0; }

    local bak="${CLAUDE_CFG}.bak.${TIMESTAMP}"
    cp "$CLAUDE_CFG" "$bak"
    ok "    backup → ${bak/$HOME/~}"

    snippet_json="$snippet" force_flag="$FORCE" cfg_path="$CLAUDE_CFG" python3 - <<'PY'
import json, os, sys
cfg = os.environ["cfg_path"]
snip = json.loads(os.environ["snippet_json"])
force = os.environ["force_flag"] == "true"
with open(cfg) as f:
    user = json.load(f)
mcp = user.setdefault("mcpServers", {})
added = skipped = 0
for k, v in snip.get("mcpServers", {}).items():
    if k in mcp and not force:
        skipped += 1
    else:
        mcp[k] = v
        added += 1
tmp = cfg + ".tmp"
with open(tmp, "w") as f:
    json.dump(user, f, indent=2, ensure_ascii=False)
os.replace(tmp, cfg)
print(f"    added={added} skipped(same-name)={skipped}")
PY
}

merge_codex() {
    local snippet
    if ! snippet="$(fetch_snippet codex-config.toml 2>/dev/null)"; then
        warn "Codex snippet fetch failed"
        return 1
    fi

    ask_yn "    Merge into ${CODEX_CFG/$HOME/~}?" Y || { warn "skipped"; return 0; }

    local bak="${CODEX_CFG}.bak.${TIMESTAMP}"
    cp "$CODEX_CFG" "$bak"
    ok "    backup → ${bak/$HOME/~}"

    # For each [mcp_servers.<name>] block in snippet, append if missing.
    local names added=0 skipped=0
    names="$(printf '%s\n' "$snippet" | sed -n 's/^\[mcp_servers\.\(.*\)\]$/\1/p')"
    for name in $names; do
        if grep -q "^\[mcp_servers\.${name}\]" "$CODEX_CFG"; then
            skipped=$((skipped+1))
            continue
        fi
        # Extract this server's block (header until next [section] or EOF)
        local block
        block="$(printf '%s\n' "$snippet" | awk -v n="$name" '
            $0 == "[mcp_servers." n "]" {p=1}
            p && NR>1 && /^\[/ && $0 != "[mcp_servers." n "]" {p=0}
            p {print}
        ')"
        printf "\n%s\n" "$block" >> "$CODEX_CFG"
        added=$((added+1))
    done
    printf "    added=%d skipped(same-name)=%d\n" "$added" "$skipped"
}

merge_opencode() {
    ask_yn "    Merge into ${OPENCODE_CFG/$HOME/~}?" Y || { warn "skipped"; return 0; }

    local bak="${OPENCODE_CFG}.bak.${TIMESTAMP}"
    cp "$OPENCODE_CFG" "$bak"
    ok "    backup → ${bak/$HOME/~}"

    # Resolve snippet source (local file or remote URL)
    local snippet_src
    if [ -n "${VIBE4FPGA_CONFIGS_DIR:-}" ] && [ -f "$VIBE4FPGA_CONFIGS_DIR/opencode-mcp-config.yaml" ]; then
        snippet_src="$VIBE4FPGA_CONFIGS_DIR/opencode-mcp-config.yaml"
    else
        # Fetch with dl() so a private-GitLab token header is applied.
        snippet_src="$(mktemp)"
        if ! dl -o "$snippet_src" "${DOWNLOAD_BASE}/opencode-mcp-config.yaml" 2>/dev/null; then
            warn "OpenCode snippet fetch failed"; rm -f "$snippet_src"; return 1
        fi
    fi

    # uv run --with pyyaml gives us yaml without polluting user's Python env.
    uv run --quiet --with pyyaml python - "$OPENCODE_CFG" "$snippet_src" "$FORCE" <<'PY'
import sys, yaml
cfg, src, force = sys.argv[1], sys.argv[2], sys.argv[3] == "true"
if src.startswith(("http://", "https://")):
    import urllib.request
    with urllib.request.urlopen(src) as r:
        snip = yaml.safe_load(r) or {}
else:
    with open(src) as f:
        snip = yaml.safe_load(f) or {}
with open(cfg) as f:
    user = yaml.safe_load(f) or {}
mcp = user.setdefault("mcp", {})
added = skipped = 0
for k, v in snip.get("mcp", {}).items():
    if k in mcp and not force:
        skipped += 1
    else:
        mcp[k] = v
        added += 1
with open(cfg, "w") as f:
    yaml.safe_dump(user, f, allow_unicode=True, sort_keys=False)
print(f"    added={added} skipped(same-name)={skipped}")
PY
}

phase_hosts() {
    say "[6/7] host config"

    local want_claude=0 want_codex=0 want_opencode=0
    if [ -n "$HOSTS_ARG" ]; then
        for h in ${HOSTS_ARG//,/ }; do
            case "$h" in
                claude)   want_claude=1 ;;
                codex)    want_codex=1 ;;
                opencode) want_opencode=1 ;;
                *) warn "unknown host: $h" ;;
            esac
        done
    else
        want_claude=1; want_codex=1; want_opencode=1
    fi

    if [ "$want_claude" = 1 ]; then
        if [ -f "$CLAUDE_CFG" ]; then
            printf "  Claude Code  (%s) ✓\n" "${CLAUDE_CFG/$HOME/~}"
            merge_claude || true
        else
            warn "Claude Code: ${CLAUDE_CFG/$HOME/~} not found, skipped"
        fi
    fi
    if [ "$want_codex" = 1 ]; then
        if [ -f "$CODEX_CFG" ]; then
            printf "  Codex CLI    (%s) ✓\n" "${CODEX_CFG/$HOME/~}"
            merge_codex || true
        else
            warn "Codex CLI: ${CODEX_CFG/$HOME/~} not found, skipped"
        fi
    fi
    if [ "$want_opencode" = 1 ]; then
        if [ -f "$OPENCODE_CFG" ]; then
            printf "  OpenCode     (%s) ✓\n" "${OPENCODE_CFG/$HOME/~}"
            merge_opencode || true
        else
            warn "OpenCode: ${OPENCODE_CFG/$HOME/~} not found, skipped"
        fi
    fi
}

# ────────────────────────────────────────────────────────────────────────────
# Phase 7 · smoke test
# ────────────────────────────────────────────────────────────────────────────
phase_smoke() {
    say "[7/7] smoke test"
    local pass=0 fail=0
    for mcp in "${MCP_BINARIES[@]}"; do
        if ! command -v "$mcp" >/dev/null 2>&1; then
            warn "$mcp not on PATH"
            fail=$((fail+1)); continue
        fi
        if smoke_one "$mcp"; then
            ok "$mcp"
            pass=$((pass+1))
        else
            warn "$mcp exited unexpectedly"
            fail=$((fail+1))
        fi
    done
    printf "    %d/%d MCPs healthy\n" "$pass" "${#MCP_BINARIES[@]}"
}

# ────────────────────────────────────────────────────────────────────────────
# Summary
# ────────────────────────────────────────────────────────────────────────────
phase_summary() {
    cat <<EOF

${C_BOLD}${C_GREEN}Done.${C_RESET}

Next steps:
  1. Install the open-source EDA tools the MCPs drive (no API key needed):
       brew install icarus-verilog verilator yosys      # macOS
       sudo apt install iverilog verilator yosys        # Debian/Ubuntu
  2. Open Claude Code (or Codex / OpenCode) in an RTL repo.
  3. Try:
       /spec2rtl    /code_review    /testbench_gen    /fpga_flow

Docs: https://github.com/${REPO_OWNER}/${REPO_NAME}#readme

EOF
}

# ────────────────────────────────────────────────────────────────────────────
# Main
# ────────────────────────────────────────────────────────────────────────────
main() {
    if [ "$VIBE4FPGA_VERSION" = "__VIBE4FPGA_VERSION__" ]; then
        err "VIBE4FPGA_VERSION placeholder not substituted."
        err "If running this script directly from a checked-out repo, set:"
        err "   VIBE4FPGA_VERSION=v0.3.0 ./scripts/install.sh"
        exit 1
    fi

    phase_banner
    phase_platform
    if ! $DEV_SKIP_INSTALL; then
        phase_uv
        phase_python_mcps
        phase_rust_binary
    fi
    phase_eda_probe
    phase_hosts
    phase_smoke
    phase_summary
}

main "$@"
