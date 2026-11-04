#!/usr/bin/env python3
# /// script
# requires-python = ">=3.11"
# dependencies = [
#   "pyyaml>=6.0",
#   "jinja2>=3.1",
# ]
# ///
"""Generate host-specific adapter files from MCP `skill.yaml` manifests.

Reads:
    packages/mcp-servers/*/skill.yaml

Writes (committed to git — CI fails on diff):
    .claude/skills/<skill_id>/SKILL.md          # per-skill Claude Code skill
    .agents/skills/**                           # Codex mirror of .claude/skills (incl. fpga_flow)
    AGENTS.md                                   # Codex mirror of CLAUDE.md
    .opencode/commands/<opencode_command>.md    # per-skill OpenCode command
    configs/codex-config.toml                   # all MCPs in one snippet
    configs/claude-mcp-config.json              # all MCPs in one snippet
    configs/opencode-mcp-config.yaml            # all MCPs in one snippet

Invocation:
    uv run --script tools/gen-skills/generate.py
    uv run --script tools/gen-skills/generate.py --check    # dry-run / drift detection
"""

from __future__ import annotations

import argparse
import json
import sys
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import yaml
from jinja2 import Environment, FileSystemLoader, StrictUndefined

REPO_ROOT  = Path(__file__).resolve().parents[2]
MCP_GLOB   = "packages/mcp-servers/*/skill.yaml"
TEMPLATES  = Path(__file__).parent / "templates"

OUT_CLAUDE_SKILLS_DIR   = REPO_ROOT / ".claude" / "skills"
# Codex-side mirrors: .agents/skills/ (same SKILL.md bodies, including the
# hand-written fpga_flow tree) and AGENTS.md (derived from CLAUDE.md).
OUT_AGENTS_SKILLS_DIR   = REPO_ROOT / ".agents" / "skills"
SRC_CLAUDE_MD           = REPO_ROOT / "CLAUDE.md"
OUT_AGENTS_MD           = REPO_ROOT / "AGENTS.md"
OUT_OPENCODE_CMDS_DIR   = REPO_ROOT / ".opencode" / "commands"
# Fleet-level host config snippets live under configs/ (not build/, which is
# the conventional gitignored Python build dir).
OUT_CONFIGS_DIR         = REPO_ROOT / "configs"
OUT_CODEX_TOML          = OUT_CONFIGS_DIR / "codex-config.toml"
OUT_CLAUDE_MCP_JSON     = OUT_CONFIGS_DIR / "claude-mcp-config.json"
OUT_OPENCODE_MCP_YAML   = OUT_CONFIGS_DIR / "opencode-mcp-config.yaml"


# ── Data model ───────────────────────────────────────────────────────────────

@dataclass
class ToolRef:
    mcp:  str
    tool: str

    @property
    def qualified(self) -> str:
        return f"{self.mcp}.{self.tool}"


@dataclass
class Skill:
    id:                str
    tools:             list[ToolRef]
    summary:           str
    claude_trigger:    str | None = None
    opencode_command:  str | None = None
    codex_alias:       str | None = None
    notes:             str | None = None
    body:              str | None = None


@dataclass
class MCP:
    mcp_name:   str
    binary:     str
    transport:  str
    env:        dict[str, list[str]] = field(default_factory=lambda: {"required": [], "optional": []})
    skills:     list[Skill]          = field(default_factory=list)

    @classmethod
    def from_yaml(cls, payload: dict[str, Any], source: Path) -> "MCP":
        try:
            return cls(
                mcp_name=payload["mcp_name"],
                binary=payload["binary"],
                transport=payload.get("transport", "stdio"),
                env=_normalize_env(payload.get("env")),
                skills=[
                    _parse_skill(s, payload["mcp_name"], source.parent)
                    for s in payload.get("skills", [])
                ],
            )
        except KeyError as exc:
            raise ValueError(f"{source}: missing required key {exc}") from None


def _normalize_env(env: Any) -> dict[str, list[str]]:
    env = env or {}
    return {
        "required": list(env.get("required") or []),
        "optional": list(env.get("optional") or []),
    }


def _parse_tool_ref(ref: str, home_mcp: str) -> ToolRef:
    """``"tool"`` → tool on this MCP; ``"other-mcp.tool"`` → cross-MCP ref."""
    if "." in ref:
        mcp, tool = ref.split(".", 1)
        return ToolRef(mcp=mcp, tool=tool)
    return ToolRef(mcp=home_mcp, tool=ref)


def _parse_skill(raw: dict[str, Any], home_mcp: str, manifest_dir: Path) -> Skill:
    if "tool" in raw:
        raise ValueError(
            f"{manifest_dir}/skill.yaml: skill {raw.get('id')!r} uses the "
            "pre-v0.4 `tool:` key; use a `tools:` list instead."
        )
    body = None
    if raw.get("body_file"):
        body_path = manifest_dir / raw["body_file"]
        body = body_path.read_text(encoding="utf-8").strip() + "\n"
    return Skill(
        id=raw["id"],
        tools=[_parse_tool_ref(t, home_mcp) for t in raw["tools"]],
        summary=raw["summary"],
        claude_trigger=raw.get("claude_trigger"),
        opencode_command=raw.get("opencode_command"),
        codex_alias=raw.get("codex_alias"),
        notes=raw.get("notes"),
        body=body,
    )


def validate_cross_refs(mcps: list[MCP]) -> list[str]:
    """Every ``other-mcp.tool`` ref must name an MCP that exists in the fleet.

    Tool-level existence is asserted per-MCP by ``test_skill_yaml_parity.py``
    (it lists the live tools); the generator stays YAML-only.
    """
    names = {m.mcp_name for m in mcps}
    errors = []
    for m in mcps:
        for sk in m.skills:
            for ref in sk.tools:
                if ref.mcp not in names:
                    errors.append(f"{m.mcp_name}:{sk.id} → unknown MCP {ref.mcp!r}")
    return errors


# ── Loaders ──────────────────────────────────────────────────────────────────

def load_manifests(repo_root: Path = REPO_ROOT) -> list[MCP]:
    """Load every `packages/mcp-servers/*/skill.yaml` in the repo."""
    mcps: list[MCP] = []
    for path in sorted(repo_root.glob(MCP_GLOB)):
        with path.open(encoding="utf-8") as f:
            raw = yaml.safe_load(f) or {}
        mcps.append(MCP.from_yaml(raw, path))
    return mcps


# ── Rendering ────────────────────────────────────────────────────────────────

def _env() -> Environment:
    env = Environment(
        loader=FileSystemLoader(TEMPLATES),
        undefined=StrictUndefined,
        keep_trailing_newline=True,
        trim_blocks=False,
        lstrip_blocks=False,
    )
    return env


def render_skill_files(mcps: list[MCP], *, env: Environment) -> dict[Path, str]:
    """One SKILL.md per skill (Claude Code) + one command.md per skill (OpenCode)."""
    out: dict[Path, str] = {}
    skill_tpl   = env.get_template("SKILL.md.j2")
    command_tpl = env.get_template("command.md.j2")
    for mcp in mcps:
        for skill in mcp.skills:
            out[OUT_CLAUDE_SKILLS_DIR / skill.id / "SKILL.md"] = skill_tpl.render(mcp=mcp, skill=skill)
            cmd_name = skill.opencode_command or skill.id
            out[OUT_OPENCODE_CMDS_DIR / f"{cmd_name}.md"]      = command_tpl.render(mcp=mcp, skill=skill)
    return out


def render_config_snippets(mcps: list[MCP], *, env: Environment) -> dict[Path, str]:
    """Whole-fleet config snippets — one file each for Claude Code, Codex, OpenCode."""
    out: dict[Path, str] = {}
    out[OUT_CODEX_TOML]        = env.get_template("codex.toml.j2").render(mcps=mcps)
    out[OUT_CLAUDE_MCP_JSON]   = _format_json(env.get_template("claude-mcp.json.j2").render(mcps=mcps))
    out[OUT_OPENCODE_MCP_YAML] = env.get_template("opencode-mcp.yaml.j2").render(mcps=mcps)
    return out


def _format_json(text: str) -> str:
    """Round-trip JSON through json.loads/dumps to normalise whitespace."""
    try:
        return json.dumps(json.loads(text), indent=2, sort_keys=False) + "\n"
    except json.JSONDecodeError:
        # Template produced something non-strict; return verbatim and let CI flag.
        return text


# ── Codex mirrors ────────────────────────────────────────────────────────────

AGENTS_MD_HEADER = (
    "# AGENTS.md\n\n"
    "> Generated from `CLAUDE.md` by `tools/gen-skills/generate.py` — do not "
    "hand-edit; edit `CLAUDE.md` and run `make gen-skills`.\n\n"
    "This file gives Codex (and other AGENTS.md-aware agents) the same "
    "repository guidance that `CLAUDE.md` gives Claude Code.\n"
)


def render_agents_md() -> dict[Path, str]:
    """AGENTS.md = CLAUDE.md minus its Claude-specific preamble."""
    if not SRC_CLAUDE_MD.is_file():
        return {}
    text = SRC_CLAUDE_MD.read_text(encoding="utf-8")
    idx = text.find("\n## ")
    body = text[idx:] if idx >= 0 else text
    return {OUT_AGENTS_MD: AGENTS_MD_HEADER + body}


def render_agents_skills(claude_files: dict[Path, str]) -> dict[Path, str]:
    """Mirror every .claude/skills file (generated or hand-written) verbatim."""
    out: dict[Path, str] = {}
    for path, content in claude_files.items():
        if path.is_relative_to(OUT_CLAUDE_SKILLS_DIR):
            out[OUT_AGENTS_SKILLS_DIR / path.relative_to(OUT_CLAUDE_SKILLS_DIR)] = content
    for path in sorted(OUT_CLAUDE_SKILLS_DIR.rglob("*.md")):
        if path in claude_files:
            continue
        text = path.read_text(encoding="utf-8")
        if GENERATED_MARKER in text:
            continue  # stale generated file; find_stale() handles it
        out[OUT_AGENTS_SKILLS_DIR / path.relative_to(OUT_CLAUDE_SKILLS_DIR)] = text
    return out


# ── File I/O ─────────────────────────────────────────────────────────────────

def write_files(files: dict[Path, str], *, check: bool) -> list[Path]:
    """Write files; when ``check=True``, compare without writing and return drifted paths."""
    drifted: list[Path] = []
    for path, content in files.items():
        path.parent.mkdir(parents=True, exist_ok=True)
        existing = path.read_text(encoding="utf-8") if path.is_file() else None
        if existing != content:
            drifted.append(path)
            if not check:
                path.write_text(content, encoding="utf-8")
    return drifted


GENERATED_MARKER = "Generated by tools/gen-skills/generate.py"


def find_stale(files: dict[Path, str]) -> list[Path]:
    """Generated skill/command files on disk that no manifest produces any more.

    Only files carrying the generator marker are considered, so hand-written
    skills such as ``fpga_flow`` are never touched.
    """
    stale: list[Path] = []
    candidates = [
        *OUT_CLAUDE_SKILLS_DIR.glob("*/SKILL.md"),
        *OUT_OPENCODE_CMDS_DIR.glob("*.md"),
    ]
    for path in candidates:
        if path in files:
            continue
        try:
            if GENERATED_MARKER in path.read_text(encoding="utf-8"):
                stale.append(path)
        except OSError:
            continue
    # Everything under .agents/skills is a mirror; anything not produced now is stale.
    for path in OUT_AGENTS_SKILLS_DIR.rglob("*"):
        if path.is_file() and path not in files:
            stale.append(path)
    return stale


# ── CLI ──────────────────────────────────────────────────────────────────────

def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument(
        "--check",
        action="store_true",
        help="Exit 1 if generated files differ from on-disk content (drift check).",
    )
    args = parser.parse_args(argv)

    mcps = load_manifests()
    if not mcps:
        print("No packages/mcp-servers/*/skill.yaml found — nothing to generate.", file=sys.stderr)
        return 0

    print(f"Loaded {len(mcps)} MCP manifests ({sum(len(m.skills) for m in mcps)} skills).", file=sys.stderr)

    ref_errors = validate_cross_refs(mcps)
    if ref_errors:
        for e in ref_errors:
            print(f"error: {e}", file=sys.stderr)
        return 1

    env   = _env()
    files = {**render_skill_files(mcps, env=env), **render_config_snippets(mcps, env=env)}
    files.update(render_agents_skills(files))
    files.update(render_agents_md())

    stale = find_stale(files)
    drifted = write_files(files, check=args.check) + stale
    if not args.check:
        for path in stale:
            path.unlink()
    if args.check and drifted:
        print("Drift detected in:", file=sys.stderr)
        for p in drifted:
            print(f"  {p.relative_to(REPO_ROOT)}", file=sys.stderr)
        print(
            "Run without --check to regenerate, then commit the result.",
            file=sys.stderr,
        )
        return 1

    if not args.check:
        action = "updated" if drifted else "already in sync"
        print(f"{len(files)} files {action} ({len(drifted)} changed).", file=sys.stderr)

    return 0


if __name__ == "__main__":  # pragma: no cover
    raise SystemExit(main())
