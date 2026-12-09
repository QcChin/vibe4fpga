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

Publishing to PyPI is off until you opt in. Until then the `python-publish`
job is skipped and the GitHub Release still goes out. To turn it on, finish
the steps below, then add the repository variable `PYPI_PUBLISH=true`
(Settings → Secrets and variables → Actions → Variables).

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
ci ─► preflight ──┬─► python-build (5 packages, parallel) ──┬─► python-publish (OIDC)
                  │                                       │
                  └─► rust-build   (4 targets, parallel) ─┤
                                                          ▼
                                                   github-release
```

`ci` is the full test suite from `ci.yml` (Windows Python + Rust tests,
toolchain e2e, drift and `/tmp` checks). If it fails, nothing is built or
published. `ci.yml` has no branch or PR trigger: it runs only on a tag push
or by hand from the Actions tab.

A failure in one `python-build` matrix cell skips its `python-publish` job
but doesn't block the other publishes. `rust-build` builds Linux targets
on Ubuntu and Windows targets on `windows-latest`. There is no macOS
prebuilt: hosted macOS runners never picked up the jobs, and macOS users
build with `cargo install`. `github-release` waits for `python-build` and `rust-build`,
not for `python-publish`, so a PyPI failure (for example, trusted publishing
not set up yet) doesn't block the GitHub Release.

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
