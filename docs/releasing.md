# Releasing

> 🌐 [中文](releasing.zh.md) · **English**

Five Python packages (`vibe4fpga-platform` + 4 MCPs; `mcp-testkit` is dev-only
and not published) plus the Rust MCP ship from a single tag. The workflow
lives at [`.github/workflows/release.yml`](../.github/workflows/release.yml).

Packages that no longer ship:

* `waveform-mcp` (Python): absorbed into the Rust `waveform-mcp-rs` in v0.3.0.
* `vibe4fpga-llm-client`: removed in v0.4.0, because no MCP calls an LLM.
* `yosys-mcp`, `quartus-mcp`, `vibe4fpga-verify-mcp`: merged into
  `eda-bridge-mcp` in v0.4.0.

The last three get one final **tombstone** release, 0.4.0, from
`packages/deprecated/<name>/`. It has the `Development Status :: 7 -
Inactive` classifier, a summary starting with "DEPRECATED", and a console
script that prints the migration steps and exits 1. The v0.4.0 tag
publishes it; after that, remove `deprecated/*` from the release matrix.
Don't add any of these packages back as real MCPs.

PyPI has no API for marking a project deprecated. After the tombstones are
published, an owner can also **yank** the 0.2.0 (and older) releases from
each project's PyPI page (Manage → Releases → Options → Yank). Yanked
versions still install when pinned exactly, so existing users are not
broken.

## One-time PyPI setup

PyPI trusted publishing requires each project to exist on PyPI and name
this repo + workflow as a trusted publisher. Do this once per package:

1. Sign up / log in at https://pypi.org
2. Create the project placeholder:
   * Go to **Your projects → Publishing → Add a pending publisher**
   * Fill in:
     - PyPI Project Name: the `name =` from that package's `pyproject.toml`
     - Owner: your GitHub org / user
     - Repository name: `vibe4fpga`
     - Workflow name: `release.yml`
     - Environment name: `release` (must match the `environment: release`
       line in the publish job)
3. Repeat for the other packages.

| Path | PyPI name |
| ---- | --------- |
| `packages/shared/platform` | `vibe4fpga-platform` |
| `packages/mcp-servers/fpga-project-mcp` | `fpga-project-mcp` |
| `packages/mcp-servers/eda-bridge-mcp` | `eda-bridge-mcp` |
| `packages/mcp-servers/instrument-mcp` | `instrument-mcp` |
| `packages/mcp-servers/datasheet-mcp` | `datasheet-mcp` |

## GitHub environment

Create a `release` environment on the repo (Settings → Environments →
New environment → `release`). You can:

* Require reviewers before the publish job runs (recommended for the
  first release while trusted publishing is being validated)
* Add secrets if you need anything beyond OIDC. The workflow as written
  needs **none**; `GITHUB_TOKEN` is provided automatically.

## Cutting a release

```bash
# 1. Bump versions in the pyproject.toml / Cargo.toml files that changed.
#    The MCPs and the Rust crate stay in lockstep (currently 0.4.0);
#    vibe4fpga-platform has its own cadence.

# 2. Sanity check local state:
make gen-skills-check    # no drift
make test                # tier 1+2 green
make test-e2e            # needs iverilog + verilator + yosys on PATH

# 3. Commit any last changes, push, and tag:
git tag -a v0.4.0 -m "Release 0.4.0"
git push origin develop
git push origin v0.4.0
```

The tag push triggers `.github/workflows/release.yml`. Jobs run in this
order:

```
preflight  ──┬─► python-build (5 packages, parallel)   ──► python-publish (OIDC)
             │
             └─► rust-build   (mac + win, parallel)     ──┐
                                                          │
                                                          ▼
                                                   github-release
```

A failure in one `python-build` matrix cell skips its `python-publish` job
but doesn't block the others. The Rust job is independent. The GitHub
release job runs only after both upstream legs finish.

## Dry-run

Trigger manually with `workflow_dispatch` and set `dry_run=true`:

* Runs `preflight` + `python-build` + `rust-build`
* **Skips** `python-publish` and `github-release`

Use it to smoke-test wheel builds on a release-candidate branch without
publishing.

## Package names

The Python MCPs publish under their bare name (`fpga-project-mcp`,
`eda-bridge-mcp`, ...). The `configs/*` host snippets reference the entry
point names, which match.

## After publishing

* Verify installs from a clean machine:
  ```bash
  uv tool install eda-bridge-mcp
  uv tool list | grep eda-bridge-mcp
  ```
  Then add it to a host and check that `/mcp` (Claude Code) lists it as
  connected.
* Announce in whatever channel the team uses.

## GitLab release (`.gitlab-ci.yml`)

The GitLab mirror runs its own pipeline on the same `vX.Y.Z` tag. The pipeline
needs no secrets: every upload uses `CI_JOB_TOKEN`.

| Stage | Job | Output |
| ----- | --- | ------ |
| preflight | `preflight` | gen-skills drift, `/tmp` gate, and a check that every MCP `pyproject.toml` and `Cargo.toml` version matches the tag |
| build | `rust:zigbuild` | `waveform-mcp-rs-<target>.tar.gz` for `x86_64/aarch64-unknown-linux-musl` (static) and `x86_64/aarch64-apple-darwin` |
| build | `rust:xwin` | `waveform-mcp-rs-<target>.zip` for `x86_64/aarch64-pc-windows-msvc` |
| build | `python:wheels` | wheels and sdists for `vibe4fpga-platform` and the 4 Python MCPs |
| publish | `publish:pypi` | wheels go to the project's PyPI registry (`/api/v4/projects/<id>/packages/pypi`) |
| publish | `publish:generic` | archives, `install.sh` / `install.ps1` (with this release's URLs filled in) and the `configs/*` snippets go to the Generic registry under `vibe4fpga/<tag>` |
| release | `release` | a GitLab Release that links every asset. Each link sets `filepath`, so `/-/releases/permalink/latest/downloads/<file>` always points at the newest release |

The Rust jobs cross-compile on ordinary Linux Docker runners
(`cargo-zigbuild` for Linux and macOS, `cargo-xwin` for Windows MSVC), so the
project needs no macOS or Windows runners. End users only download the
binary and never need a Rust toolchain.

End-user install:

```bash
curl -fsSL https://<gitlab-host>/<group>/vibe4fpga/-/releases/permalink/latest/downloads/install.sh | sh
```

```powershell
irm https://<gitlab-host>/<group>/vibe4fpga/-/releases/permalink/latest/downloads/install.ps1 | iex
```

On a private project, export `VIBE4FPGA_GITLAB_TOKEN` (any token with
`read_api` scope) before running the installer, and pass the same header to the
first download (`curl -H "PRIVATE-TOKEN: $VIBE4FPGA_GITLAB_TOKEN" ...`). The
installer adds the token to its asset downloads and to the uv index URL.

Requirements on the GitLab side:

* Package registry enabled (Settings → General → Visibility → Packages).
* Runners using the Docker executor with access to `ghcr.io` and Docker Hub.
  If the runners can't reach them, set the `*_IMAGE` CI/CD variables to a
  mirror.
* Running the pipeline by hand (Build → Pipelines → Run pipeline) does a dry
  run: it builds everything and skips the publish and release stages.
