#Requires -Version 5.1
<#
.SYNOPSIS
    vibe4fpga end-user installer (Windows / PowerShell).

.DESCRIPTION
    One-liner:
        irm https://github.com/QcChin/vibe4fpga/releases/latest/download/install.ps1 | iex

    Installs:
      * 7 Python MCP servers from PyPI (via uv tool install)
      * 1 Rust MCP binary from GitHub Release (no Rust toolchain required)
      * merges MCP config into detected agent hosts (Claude Code / Codex / OpenCode)

    Requires only an internet connection and write access to
    $HOME\.local\bin and the host config files. Does NOT modify environment
    variables persistently or write secrets.

.PARAMETER Yes
    Skip all confirmation prompts.

.PARAMETER Force
    Overwrite existing host config entries (default: skip same-named).

.PARAMETER Hosts
    Comma-separated subset to configure: claude,codex,opencode.
    Default: auto-detect every installed host.

.PARAMETER DevSkipInstall
    Internal flag used by dev-bootstrap.ps1 — skip phases 2/3/4, only run
    host config merge and smoke test.
#>

[CmdletBinding()]
param(
    [switch]$Yes,
    [switch]$Force,
    [string]$Hosts,
    [switch]$DevSkipInstall
)

$ErrorActionPreference = 'Stop'

# ── Constants (release.yml substitutes __VIBE4FPGA_VERSION__ at tag time) ────
$VibeVersion = if ($env:VIBE4FPGA_VERSION) { $env:VIBE4FPGA_VERSION } else { '__VIBE4FPGA_VERSION__' }
$RepoOwner = 'QcChin'
$RepoName = 'vibe4fpga'
$GhReleaseBase = "https://github.com/$RepoOwner/$RepoName/releases/download/$VibeVersion"

# GitLab CI (.gitlab-ci.yml) substitutes these; GitHub releases leave the
# placeholders and fall back to GitHub Release assets + PyPI.
$DownloadBase = if ($env:VIBE4FPGA_DOWNLOAD_BASE) { $env:VIBE4FPGA_DOWNLOAD_BASE } else { '__VIBE4FPGA_DOWNLOAD_BASE__' }
if ($DownloadBase.StartsWith('__')) { $DownloadBase = $GhReleaseBase }
$PyIndex = if ($env:VIBE4FPGA_PY_INDEX) { $env:VIBE4FPGA_PY_INDEX } else { '__VIBE4FPGA_PY_INDEX__' }
if ($PyIndex.StartsWith('__')) { $PyIndex = '' }
# Private GitLab project: a token with read_api scope.
$GitlabToken = $env:VIBE4FPGA_GITLAB_TOKEN
$DlHeaders = @{}
if ($GitlabToken) { $DlHeaders['PRIVATE-TOKEN'] = $GitlabToken }

$PyPyPiPackages = @(
    'fpga-project-mcp', 'eda-bridge-mcp', 'instrument-mcp', 'datasheet-mcp'
)
$McpBinaries = @(
    'fpga-project-mcp', 'eda-bridge-mcp', 'instrument-mcp', 'datasheet-mcp',
    'waveform-mcp-rs'
)

$Timestamp = Get-Date -Format 'yyyyMMdd-HHmmss'
$ClaudeCfg = Join-Path $HOME '.claude.json'
$CodexCfg = Join-Path $HOME '.codex\config.toml'
$OpencodeCfg = Join-Path $env:APPDATA 'opencode\config.yaml'

# ── Console output helpers ──────────────────────────────────────────────────
function Say  { param($Msg) Write-Host $Msg -ForegroundColor Cyan }
function Ok   { param($Msg) Write-Host "  ✓ $Msg" -ForegroundColor Green }
function Warn { param($Msg) Write-Host "  ⚠ $Msg" -ForegroundColor Yellow }
function Err  { param($Msg) Write-Host "error: $Msg" -ForegroundColor Red }

function Ask-YesNo {
    param([string]$Prompt, [bool]$Default = $true)
    if ($Yes) { return $true }
    $hint = if ($Default) { '[Y/n]' } else { '[y/N]' }
    $reply = Read-Host "  $Prompt $hint"
    if ([string]::IsNullOrWhiteSpace($reply)) { return $Default }
    return $reply -match '^[Yy]'
}

# ── Phase 1 · banner + platform detection ───────────────────────────────────
function Phase-Banner {
    Write-Host ""
    Write-Host "vibe4fpga installer · $VibeVersion" -ForegroundColor White
    Write-Host "──────────────────────────────────────────────" -ForegroundColor Cyan
}

$script:RustTarget = ''
$script:RustExt = ''
function Phase-Platform {
    Say "[1/7] platform"
    $arch = $env:PROCESSOR_ARCHITECTURE
    if ($arch -eq 'AMD64') {
        $script:RustTarget = 'x86_64-pc-windows-msvc'
        $script:RustExt = 'zip'
        Ok "Windows x86_64"
    }
    elseif ($arch -eq 'ARM64') {
        $script:RustTarget = 'aarch64-pc-windows-msvc'
        $script:RustExt = 'zip'
        Ok "Windows ARM64"
    }
    else {
        Err "unsupported architecture: $arch"
        exit 1
    }
}

# ── Phase 2 · ensure uv ─────────────────────────────────────────────────────
function Phase-Uv {
    Say "[2/7] uv + Python"
    if (Get-Command uv -ErrorAction SilentlyContinue) {
        $ver = (uv --version 2>&1) -replace '^uv\s+', ''
        Ok "uv $ver"
    }
    else {
        Warn "uv not found, installing via astral.sh installer..."
        try {
            Invoke-RestMethod 'https://astral.sh/uv/install.ps1' | Invoke-Expression
            # Add to current session PATH
            $env:Path = "$HOME\.local\bin;$HOME\.cargo\bin;$env:Path"
        }
        catch {
            Err "uv install failed. See https://docs.astral.sh/uv/getting-started/installation/"
            exit 1
        }
        if (-not (Get-Command uv -ErrorAction SilentlyContinue)) {
            Err "uv still not on PATH after install."
            exit 1
        }
        Ok "uv installed"
    }

    # Ensure a uv-managed Python 3.12
    $pyCheck = uv python find 3.12 2>&1
    if ($LASTEXITCODE -eq 0) {
        Ok "Python 3.12 already managed by uv"
    }
    else {
        Warn "installing Python 3.12 via uv..."
        uv python install 3.12 *>$null
        if ($LASTEXITCODE -ne 0) { Err "uv python install 3.12 failed"; exit 1 }
        Ok "Python 3.12 installed (uv-managed)"
    }
}

# ── Phase 3 · install Python MCPs from PyPI ─────────────────────────────────
function Phase-PythonMcps {
    Say "[3/7] python MCPs (PyPI)"
    $failed = 0
    $indexArgs = @()
    if ($PyIndex) {
        $idx = $PyIndex
        # GitLab PyPI registry auth: any username + token as password.
        if ($GitlabToken) { $idx = $idx -replace '://', "://token:$GitlabToken@" }
        # Searched before PyPI; deps that aren't there (mcp, pydantic...) come from PyPI.
        $indexArgs = @('--index', $idx)
    }
    foreach ($pkg in $PyPyPiPackages) {
        uv tool install --python 3.12 @indexArgs $pkg --reinstall *>$null
        if ($LASTEXITCODE -eq 0) { Ok $pkg }
        else { Warn "$pkg failed; retry: uv tool install --python 3.12 $pkg"; $failed++ }
    }
    if ($failed -gt 0) { Warn "$failed package(s) failed; host config will still try them" }
}

# ── Phase 4 · download Rust MCP binary ──────────────────────────────────────
function Phase-RustBinary {
    Say "[4/7] waveform-mcp-rs (Rust binary)"
    if (-not $script:RustTarget) {
        Warn "skipped: no prebuilt for this platform"
        return
    }

    $archive = "waveform-mcp-rs-$($script:RustTarget).$($script:RustExt)"
    $url = "$DownloadBase/$archive"
    $tmp = New-Item -ItemType Directory -Path (Join-Path $env:TEMP "v4f-$(Get-Random)")
    try {
        try {
            Invoke-WebRequest -UseBasicParsing -Headers $DlHeaders -Uri $url -OutFile (Join-Path $tmp $archive) -ErrorAction Stop
        }
        catch {
            Warn "download failed: $url"
            Warn "  (release $VibeVersion may not be published yet; skipping)"
            return
        }
        Expand-Archive -Path (Join-Path $tmp $archive) -DestinationPath $tmp -Force
        $bin = Get-ChildItem -Path $tmp -Recurse -Filter 'waveform-mcp-rs.exe' | Select-Object -First 1
        if (-not $bin) { Warn "binary not found in archive"; return }

        $destDir = Join-Path $HOME '.local\bin'
        New-Item -ItemType Directory -Path $destDir -Force | Out-Null
        Copy-Item -Path $bin.FullName -Destination (Join-Path $destDir 'waveform-mcp-rs.exe') -Force
        Ok "$destDir\waveform-mcp-rs.exe"
    }
    finally {
        Remove-Item -Recurse -Force $tmp -ErrorAction SilentlyContinue
    }
}

# ── Phase 5 · probe optional EDA tools ──────────────────────────────────────
function Phase-EdaProbe {
    Say "[5/7] external EDA tools (optional)"
    $tools = @('vivado', 'quartus_sh', 'yosys', 'verilator', 'iverilog', 'gtkwave')
    $found = 0
    foreach ($t in $tools) {
        if (Get-Command $t -ErrorAction SilentlyContinue) {
            Ok $t; $found++
        }
        else {
            Warn "$t not on PATH"
        }
    }
    Write-Host "    $found/$($tools.Count) EDA tools detected; missing ones only block their own MCPs."
}

# ── Phase 6 · host config merge ─────────────────────────────────────────────
function Get-Snippet {
    param([string]$Filename)
    if ($env:VIBE4FPGA_CONFIGS_DIR -and (Test-Path (Join-Path $env:VIBE4FPGA_CONFIGS_DIR $Filename))) {
        Get-Content -Raw (Join-Path $env:VIBE4FPGA_CONFIGS_DIR $Filename)
    }
    else {
        Invoke-WebRequest -UseBasicParsing -Headers $DlHeaders -Uri "$DownloadBase/$Filename" | Select-Object -ExpandProperty Content
    }
}

function Merge-Claude {
    try {
        $snippetText = Get-Snippet 'claude-mcp-config.json'
        $snippet = $snippetText | ConvertFrom-Json
    }
    catch { Warn "Claude snippet fetch failed: $_"; return }

    if (-not (Ask-YesNo "    Merge 8 MCP servers into ~/.claude.json?")) { Warn "skipped"; return }

    $bak = "$ClaudeCfg.bak.$Timestamp"
    Copy-Item -Path $ClaudeCfg -Destination $bak -Force
    Ok "    backup → $($bak.Replace($HOME, '~'))"

    $user = Get-Content -Raw $ClaudeCfg | ConvertFrom-Json
    if (-not $user.mcpServers) { $user | Add-Member -NotePropertyName mcpServers -NotePropertyValue (New-Object PSObject) -Force }

    $added = 0; $skipped = 0
    foreach ($prop in $snippet.mcpServers.PSObject.Properties) {
        $exists = $user.mcpServers.PSObject.Properties.Name -contains $prop.Name
        if ($exists -and -not $Force) { $skipped++ }
        else {
            $user.mcpServers | Add-Member -NotePropertyName $prop.Name -NotePropertyValue $prop.Value -Force
            $added++
        }
    }
    $user | ConvertTo-Json -Depth 20 | Set-Content -Path $ClaudeCfg -Encoding UTF8
    Write-Host "    added=$added skipped(same-name)=$skipped"
}

function Merge-Codex {
    try { $snippetText = Get-Snippet 'codex-config.toml' }
    catch { Warn "Codex snippet fetch failed"; return }

    if (-not (Ask-YesNo "    Merge into ~/.codex/config.toml?")) { Warn "skipped"; return }

    $bak = "$CodexCfg.bak.$Timestamp"
    Copy-Item -Path $CodexCfg -Destination $bak -Force
    Ok "    backup → $($bak.Replace($HOME, '~'))"

    $existing = Get-Content -Raw $CodexCfg
    $names = [regex]::Matches($snippetText, '(?m)^\[mcp_servers\.([a-z0-9-]+)\]') | ForEach-Object { $_.Groups[1].Value }
    $added = 0; $skipped = 0
    foreach ($name in $names) {
        if ($existing -match "(?m)^\[mcp_servers\.$name\]") { $skipped++; continue }
        # extract this server's block (header until next [section] or EOF)
        $pattern = "(?ms)^\[mcp_servers\.$name\].*?(?=^\[|\z)"
        $block = [regex]::Match($snippetText, $pattern).Value.TrimEnd()
        Add-Content -Path $CodexCfg -Value "`n$block"
        $added++
    }
    Write-Host "    added=$added skipped(same-name)=$skipped"
}

function Merge-Opencode {
    if (-not (Ask-YesNo "    Merge into ~/.config/opencode/config.yaml?")) { Warn "skipped"; return }

    $bak = "$OpencodeCfg.bak.$Timestamp"
    Copy-Item -Path $OpencodeCfg -Destination $bak -Force
    Ok "    backup → $bak"

    # Resolve snippet source
    if ($env:VIBE4FPGA_CONFIGS_DIR -and (Test-Path (Join-Path $env:VIBE4FPGA_CONFIGS_DIR 'opencode-mcp-config.yaml'))) {
        $snippetSrc = (Join-Path $env:VIBE4FPGA_CONFIGS_DIR 'opencode-mcp-config.yaml')
    }
    else {
        # Fetch here so a private-GitLab token header is applied.
        $snippetSrc = Join-Path $env:TEMP "v4f-opencode-$(Get-Random).yaml"
        try {
            Invoke-WebRequest -UseBasicParsing -Headers $DlHeaders -Uri "$DownloadBase/opencode-mcp-config.yaml" -OutFile $snippetSrc -ErrorAction Stop
        }
        catch { Warn "OpenCode snippet fetch failed: $_"; return }
    }

    # YAML lives in uv-with-pyyaml ephemeral env
    $forceStr = if ($Force) { 'true' } else { 'false' }
    $py = @"
import sys, yaml
cfg, src, force = sys.argv[1], sys.argv[2], sys.argv[3] == 'true'
if src.startswith(('http://', 'https://')):
    import urllib.request
    with urllib.request.urlopen(src) as r:
        snip = yaml.safe_load(r) or {}
else:
    with open(src) as f:
        snip = yaml.safe_load(f) or {}
with open(cfg) as f:
    user = yaml.safe_load(f) or {}
mcp = user.setdefault('mcp', {})
added = skipped = 0
for k, v in snip.get('mcp', {}).items():
    if k in mcp and not force:
        skipped += 1
    else:
        mcp[k] = v
        added += 1
with open(cfg, 'w') as f:
    yaml.safe_dump(user, f, allow_unicode=True, sort_keys=False)
print(f'    added={added} skipped(same-name)={skipped}')
"@
    $py | uv run --quiet --with pyyaml python - $OpencodeCfg $snippetSrc $forceStr
}

function Phase-Hosts {
    Say "[6/7] host config"

    $wantClaude = $wantCodex = $wantOpencode = $false
    if ($Hosts) {
        foreach ($h in $Hosts.Split(',')) {
            switch ($h.Trim()) {
                'claude'   { $wantClaude = $true }
                'codex'    { $wantCodex = $true }
                'opencode' { $wantOpencode = $true }
                default    { Warn "unknown host: $h" }
            }
        }
    }
    else {
        $wantClaude = $wantCodex = $wantOpencode = $true
    }

    if ($wantClaude) {
        if (Test-Path $ClaudeCfg) { Write-Host "  Claude Code  ($ClaudeCfg) ✓"; Merge-Claude }
        else { Warn "Claude Code: $ClaudeCfg not found, skipped" }
    }
    if ($wantCodex) {
        if (Test-Path $CodexCfg) { Write-Host "  Codex CLI    ($CodexCfg) ✓"; Merge-Codex }
        else { Warn "Codex CLI: $CodexCfg not found, skipped" }
    }
    if ($wantOpencode) {
        if (Test-Path $OpencodeCfg) { Write-Host "  OpenCode     ($OpencodeCfg) ✓"; Merge-Opencode }
        else { Warn "OpenCode: $OpencodeCfg not found, skipped" }
    }
}

# ── Phase 7 · smoke test ────────────────────────────────────────────────────
function Smoke-One {
    param([string]$Exe)
    try {
        $p = Start-Process -FilePath $Exe -PassThru -NoNewWindow -RedirectStandardOutput 'NUL' -RedirectStandardError 'NUL'
    }
    catch { return $false }
    Start-Sleep -Seconds 2
    if (-not $p.HasExited) {
        Stop-Process -Id $p.Id -Force -ErrorAction SilentlyContinue
        return $true
    }
    return $false
}

function Phase-Smoke {
    Say "[7/7] smoke test"
    $pass = 0; $fail = 0
    foreach ($mcp in $McpBinaries) {
        if (-not (Get-Command $mcp -ErrorAction SilentlyContinue)) {
            Warn "$mcp not on PATH"; $fail++; continue
        }
        if (Smoke-One -Exe $mcp) { Ok $mcp; $pass++ }
        else { Warn "$mcp exited unexpectedly"; $fail++ }
    }
    Write-Host "    $pass/$($McpBinaries.Count) MCPs healthy"
}

# ── Summary ─────────────────────────────────────────────────────────────────
function Phase-Summary {
    Write-Host ""
    Write-Host "Done." -ForegroundColor Green
    Write-Host ""
    Write-Host "Next steps:"
    Write-Host "  1. Install the open-source EDA tools the MCPs drive (no API key needed):"
    Write-Host "       OSS CAD Suite: https://github.com/YosysHQ/oss-cad-suite-build (iverilog, verilator, yosys)"
    Write-Host "  2. Open Claude Code (or Codex / OpenCode) in an RTL repo."
    Write-Host "  3. Try /spec2rtl, /code_review, /testbench_gen, /fpga_flow"
    Write-Host ""
    Write-Host "Docs: https://github.com/$RepoOwner/$RepoName#readme"
}

# ── Main ────────────────────────────────────────────────────────────────────
function Main {
    if ($VibeVersion -eq '__VIBE4FPGA_VERSION__') {
        Err "VIBE4FPGA_VERSION placeholder not substituted."
        Err "If running this script directly from a checked-out repo, set:"
        Err "   `$env:VIBE4FPGA_VERSION = 'v0.3.0'; .\scripts\install.ps1"
        exit 1
    }

    Phase-Banner
    Phase-Platform
    if (-not $DevSkipInstall) {
        Phase-Uv
        Phase-PythonMcps
        Phase-RustBinary
    }
    Phase-EdaProbe
    Phase-Hosts
    Phase-Smoke
    Phase-Summary
}

Main
