"""RTL file scanner — walks a project directory and extracts module structure.

Parsing is done with `pyslang <https://sv-lang.com>`_ (the slang SystemVerilog
front-end), so module/port/instance extraction works on a real syntax tree:

* instantiations inside ``generate`` blocks are found;
* parameterised instances (``foo #(.W(8)) u_foo (...)``) resolve to ``foo``;
* the preprocessor runs, so ```define`` / ```ifdef`` / ```include`` behave as a
  simulator would with no extra defines (``ifdef``-disabled code is ignored);
* ``interface`` / ``package`` / ``program`` declarations are not reported as
  modules, and interface instances are not reported as module instances;
* several modules per file are each attributed their own instances.

Supported extensions: ``.v``, ``.sv``, ``.vh``, ``.svh``. VHDL is **not**
supported.

Each file is parsed on its own (no elaboration). Directories containing
``.vh`` / ``.svh`` headers are added as include directories so that shared
``define`` headers resolve. Files with lexer/parser errors are skipped and
listed in ``ScanResult.parse_errors``; preprocessor problems (missing include,
undefined macro) are reported in ``ScanResult.warnings`` and the file is still
scanned.
"""

from __future__ import annotations

import re
from collections import Counter
from dataclasses import dataclass, field
from pathlib import Path

import pyslang
from pyslang.syntax import SyntaxKind, SyntaxTree

RTL_EXTENSIONS = {".v", ".sv", ".vh", ".svh"}
HEADER_EXTENSIONS = {".vh", ".svh"}

_FATAL_SUBSYSTEMS = {
    pyslang.DiagSubsystem.Lexer,
    pyslang.DiagSubsystem.Parser,
}

_MAX_ERRORS_PER_FILE = 5
_DIAG_LINE_RE = re.compile(r":\d+:\d+: (error|warning): ")


# ── Data models ───────────────────────────────────────────────────────────────

@dataclass
class ModuleInfo:
    name: str
    file_path: str
    line: int
    signals: list[str] = field(default_factory=list)
    instantiates: list[str] = field(default_factory=list)  # child module names
    ports: list[dict] = field(default_factory=list)  # {name, direction, width_text}


@dataclass
class ScanResult:
    project_path: str
    file_count: int
    module_count: int
    modules: dict[str, ModuleInfo]
    files: list[str]
    parse_errors: list[dict] = field(default_factory=list)  # {file, errors}
    warnings: list[dict] = field(default_factory=list)  # {file, messages}


# ── Syntax-tree helpers ───────────────────────────────────────────────────────

def _nodes(seq) -> list:
    """Drop separator tokens from a slang SeparatedSyntaxList."""
    return [n for n in seq if hasattr(n, "kind") and not hasattr(n, "valueText")]


def _dims_text(data_type) -> str:
    if data_type is None or not hasattr(data_type, "dimensions"):
        return ""
    return "".join(str(d).strip() for d in data_type.dimensions)


def _header_direction(header) -> str:
    direction = getattr(header, "direction", None)
    return direction.valueText if direction is not None else ""


def _ansi_ports(module) -> list[dict]:
    port_list = module.header.ports
    if port_list is None or port_list.kind != SyntaxKind.AnsiPortList:
        return []
    ports: list[dict] = []
    last_dir = ""
    last_width = ""
    for p in _nodes(port_list.ports):
        if p.kind != SyntaxKind.ImplicitAnsiPort:
            continue
        header = p.header
        direction = _header_direction(header)
        width = _dims_text(getattr(header, "dataType", None))
        if direction:
            last_dir, last_width = direction, width
        else:
            # `input [3:0] a, b` — `b` inherits direction and type.
            direction = last_dir
            width = width or last_width
        ports.append({
            "name":       p.declarator.name.valueText,
            "direction":  direction,
            "width_text": width,
        })
    return ports


def _declarator_names(node) -> list[str]:
    return [
        d.name.valueText
        for d in _nodes(getattr(node, "declarators", []))
        if hasattr(d, "name")
    ]


def _collect_module_body(module) -> tuple[list[dict], list[str], list[str]]:
    """Return (non-ANSI ports, declared signal names, instantiated type names)."""
    non_ansi_ports: list[dict] = []
    signals: list[str] = []
    inst_types: list[str] = []

    def visit(node):
        kind = node.kind
        if kind == SyntaxKind.PortDeclaration:
            header = node.header
            for name in _declarator_names(node):
                non_ansi_ports.append({
                    "name":       name,
                    "direction":  _header_direction(header),
                    "width_text": _dims_text(getattr(header, "dataType", None)),
                })
        elif kind in (SyntaxKind.NetDeclaration, SyntaxKind.DataDeclaration):
            signals.extend(_declarator_names(node))
        elif kind == SyntaxKind.HierarchyInstantiation:
            inst_types.append(node.type.valueText)

    for member in module.members:
        member.visit(visit)
    return non_ansi_ports, signals, inst_types


def _diag_messages(source_manager, diags) -> list[str]:
    text = pyslang.DiagnosticEngine.reportAll(source_manager, diags)
    # reportAll emits "path:line:col: error: msg" followed by source excerpt lines.
    return [
        line for line in text.splitlines()
        if _DIAG_LINE_RE.search(line)
    ][:_MAX_ERRORS_PER_FILE]


# ── Core scanner ──────────────────────────────────────────────────────────────

def scan(project_path: str) -> ScanResult:
    """Scan RTL file tree, extract module declarations and instantiation graph."""
    root = Path(project_path)
    files = sorted(
        f for f in root.rglob("*")
        if f.is_file() and f.suffix.lower() in RTL_EXTENSIONS
    )

    source_manager = pyslang.SourceManager()
    include_dirs = {
        str(f.parent) for f in files if f.suffix.lower() in HEADER_EXTENSIONS
    }
    for inc_dir in sorted(include_dirs):
        source_manager.addUserDirectories(inc_dir)

    modules: dict[str, ModuleInfo] = {}
    raw_instances: dict[str, list[str]] = {}
    parse_errors: list[dict] = []
    warnings: list[dict] = []

    for fp in files:
        if fp.suffix.lower() in HEADER_EXTENSIONS:
            continue  # headers are pulled in via `include, not parsed standalone
        try:
            tree = SyntaxTree.fromFile(str(fp), source_manager)
        except Exception as exc:  # unreadable file, encoding issue
            parse_errors.append({"file": str(fp), "errors": [str(exc)]})
            continue

        fatal, soft = [], []
        for d in tree.diagnostics:
            is_fatal = d.isError() and d.code.getSubsystem() in _FATAL_SUBSYSTEMS
            (fatal if is_fatal else soft).append(d)
        if fatal:
            parse_errors.append({
                "file":   str(fp),
                "errors": _diag_messages(source_manager, fatal),
            })
            continue
        if soft:
            warnings.append({
                "file":     str(fp),
                "messages": _diag_messages(source_manager, soft),
            })

        for member in tree.root.members:
            if member.kind != SyntaxKind.ModuleDeclaration:
                continue
            name = member.header.name.valueText
            line = source_manager.getLineNumber(member.header.name.location)
            non_ansi_ports, body_signals, inst_types = _collect_module_body(member)
            ports = _ansi_ports(member) or non_ansi_ports
            port_names = [p["name"] for p in ports]
            signals = port_names + [s for s in body_signals if s not in port_names]
            modules[name] = ModuleInfo(
                name=name,
                file_path=str(fp),
                line=line,
                signals=signals,
                ports=ports,
            )
            raw_instances[name] = inst_types

    # Resolve instance types against the set of known modules. Interfaces,
    # vendor primitives and undeclared cells are dropped.
    for name, inst_types in raw_instances.items():
        seen: set[str] = set()
        for t in inst_types:
            if t in modules and t != name and t not in seen:
                modules[name].instantiates.append(t)
                seen.add(t)

    return ScanResult(
        project_path=project_path,
        file_count=len(files),
        module_count=len(modules),
        modules=modules,
        files=[str(f) for f in files],
        parse_errors=parse_errors,
        warnings=warnings,
    )


def to_dict(result: ScanResult) -> dict:
    return {
        "project_path": result.project_path,
        "file_count": result.file_count,
        "module_count": result.module_count,
        "modules": {
            name: {
                "file": info.file_path,
                "line": info.line,
                "ports": info.ports,
                "signals": info.signals[:50],  # cap to avoid huge payloads
                "instantiates": info.instantiates,
            }
            for name, info in result.modules.items()
        },
        "files": result.files,
        "parse_errors": result.parse_errors,
        "warnings": result.warnings,
    }


def build_hierarchy(scan_result: ScanResult, top_module: str | None = None) -> dict:
    """Return module hierarchy as a nested tree JSON."""
    modules = scan_result.modules

    # Detect root modules (not instantiated by any other module)
    instantiated: set[str] = set()
    for info in modules.values():
        instantiated.update(info.instantiates)

    roots = [n for n in modules if n not in instantiated]
    if top_module:
        roots = [top_module] if top_module in modules else roots

    def build_tree(name: str, visited: frozenset) -> dict:
        if name not in modules:
            return {"name": name, "missing": True, "children": []}
        if name in visited:
            return {"name": name, "cyclic": True, "children": []}
        info = modules[name]
        return {
            "name": name,
            "file": info.file_path,
            "line": info.line,
            "children": [
                build_tree(child, visited | {name})
                for child in info.instantiates
            ],
        }

    return {
        "roots": roots,
        "trees": [build_tree(r, frozenset()) for r in roots],
    }


def search_signal(scan_result: ScanResult, signal_name: str) -> list[dict]:
    """Cross-file search for signal definitions and references (text match)."""
    results = []
    pattern = re.compile(rf"\b{re.escape(signal_name)}\b")

    for fp_str in scan_result.files:
        fp = Path(fp_str)
        try:
            lines = fp.read_text(errors="replace").splitlines()
        except OSError:
            continue

        for line_no, line_text in enumerate(lines, start=1):
            if pattern.search(line_text):
                results.append({
                    "file": fp_str,
                    "line": line_no,
                    "text": line_text.strip(),
                })

    return results


def analyze_naming_conventions(scan_result: ScanResult) -> dict:
    """Statistical naming convention analysis with confidence scores.

    Only returns conventions where confidence > 0.70. Clock/reset naming is
    counted over the syntax-tree signal lists (ports + declarations), not raw
    text, so comments and strings no longer skew the result.
    """
    conventions: dict = {}
    all_signals = [s for info in scan_result.modules.values() for s in info.signals]

    # ── Clock / reset signal naming ───────────────────────────────────────────
    clk_counter: Counter = Counter()
    rst_counter: Counter = Counter()
    for sig in all_signals:
        low = sig.lower()
        if re.match(r"^(clk|clock)", low) or re.search(r"_(clk|clock)$", low):
            clk_counter[low] += 1
        if re.match(r"^(rst|reset|arst|nrst)", low) or re.search(
            r"_(rst|reset)(_n)?$", low
        ):
            rst_counter[low] += 1

    if clk_counter:
        top, count = clk_counter.most_common(1)[0]
        conf = count / sum(clk_counter.values())
        if conf > 0.70:
            conventions["clock_signal"] = {"pattern": top, "confidence": round(conf, 2)}

    if rst_counter:
        top, count = rst_counter.most_common(1)[0]
        conf = count / sum(rst_counter.values())
        if conf > 0.70:
            conventions["reset_signal"] = {"pattern": top, "confidence": round(conf, 2)}

    # ── Module name prefixes ──────────────────────────────────────────────────
    mod_names = list(scan_result.modules.keys())
    if len(mod_names) >= 3:
        prefix_counter: Counter = Counter()
        for name in mod_names:
            m = re.match(r"^([a-z]{2,4}_)", name)
            if m:
                prefix_counter[m.group(1)] += 1
        if prefix_counter:
            top, count = prefix_counter.most_common(1)[0]
            conf = count / len(mod_names)
            if conf > 0.70:
                conventions["module_prefix"] = {
                    "pattern": top, "confidence": round(conf, 2),
                }

    # ── Signal suffix patterns (e.g., _r for registered, _n for active-low) ──
    if all_signals:
        suffix_counter: Counter = Counter()
        for sig in all_signals:
            m = re.search(r"(_[rniod])$", sig)
            if m:
                suffix_counter[m.group(1)] += 1
        if suffix_counter:
            top, count = suffix_counter.most_common(1)[0]
            conf = count / len(all_signals)
            if conf > 0.70:
                conventions["signal_suffix"] = {
                    "pattern": top, "confidence": round(conf, 2),
                }

    return conventions
