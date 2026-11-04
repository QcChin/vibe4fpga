# Phase 4 — RTL (per-module review log)

> One file per module: `docs/fpga/04_rtl_review/<module_name>.md`.
> Written by the skill after you write the RTL for an approved Phase 3
> spec and run `eda-bridge-mcp.check_rtl` on it.

## Source of truth
- `docs/fpga/03_module_specs/{{module_name}}.md` (the approved spec)
- `rtl/{{module_name}}.v` (the code this review covers)

## Generation record
| Field | Value |
|-------|-------|
| Spec file        | `docs/fpga/03_module_specs/{{module_name}}.md` |
| Spec SHA         | {{git sha of spec file at generation time}} |
| Written at       | {{ISO timestamp}} |
| Project context  | `analyze_naming_conventions_tool` / `get_interface_neighbors` on `{{repo path}}` |
| check_rtl rounds | {{number of check → fix iterations}} |
| Autonomous decisions | {{advisory ambiguities you resolved; each also a comment in the RTL}} |

## Tool findings (`check_rtl`)
Paste the findings from Verilator + Yosys verbatim, grouped by `category`.
These are facts from tools. `error` severity blocks Phase 4 exit, and so
does any `latch`, `multi_driver` or `comb_loop` finding.

| Tool | Severity | Category | File:line | Message |
|------|----------|----------|-----------|---------|
| {{verilator / yosys}} | {{error / warning}} | {{category}} | {{file:line}} | {{message}} |

If `tools_missing` was non-empty, list the checks that did not run.

## Host review (judgement, not tool-proven)
Label each item as your own judgement:
- **CDC**: {{signals crossing clock domains and their synchronizers, or "single clock domain"}}
- **Reset coverage**: {{registers missing from the reset branch, or "all state reset"}}
- **Signedness**: {{mixed signed/unsigned arithmetic, or "none"}}
- **Spec intent**: {{behaviour that is clean but differs from the spec}}

## Accepted deviations
Sometimes the RTL makes a choice that differs from the spec for a good
reason (e.g. the spec said "pipeline 2 stages", and 1 stage was enough
because the combinational path is trivial). Record each:

- **Deviation**: {{what the spec said vs what was generated}}
  **Rationale**: {{why this is acceptable}}
  **Follow-up**: {{any Phase 5 coverage point added for this}}

## Manual edits (post-generation)
If you edited the generated RTL by hand, record what + why. This is
important for reproducibility — next regeneration needs to either merge
or supersede these edits.

- {{edit summary}} — {{rationale}}

## Inputs to Phase 5
When this module's review exits cleanly, Phase 5 (verification) will use:
- Coverage points from `docs/fpga/03_module_specs/{{module_name}}.md`
  §Verification hints
- Warnings from this review (drive extra directed tests)
- The spec's edge-case enumeration (drive stress cases)

---

## Phase 4 exit gate (per module)

- [ ] RTL file exists at `rtl/{{module_name}}.v`
- [ ] `check_rtl` reports zero `error` findings and no `latch` /
      `multi_driver` / `comb_loop` findings, with `tools_missing` empty
- [ ] Host-review items resolved or documented as accepted deviations
- [ ] Every `warning` is either dismissed with rationale or forwarded
      as a Phase 5 coverage point
- [ ] Manual edits (if any) logged
- [ ] User approval: reply **"approve RTL for {{module_name}}"** or tick

Phase 4 overall is complete when **every** module has an approved
review log. At that point Phase 5 unlocks for each module in parallel.
