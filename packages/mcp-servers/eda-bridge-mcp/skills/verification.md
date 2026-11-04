## Workflow

1. Collect raw reports by running the tools; do not summarise them by hand:
   - lint: `run_lint` or `check_rtl` (pass its findings text);
   - simulation: the `stdout` from `run_simulation`;
   - formal (optional): the SymbiYosys log;
   - synthesis (optional): the timing summary.
2. If a spec exists, check it clause by clause yourself. Build a list of
   `{clause, status}` items, where status is one of:
   - `PASS`;
   - `FAIL`;
   - `DECLARED`: the RTL made a choice the spec does not cover.
3. Call `eda-bridge-mcp.score_verification` with the reports and the clause
   list.
4. Report the score, the verdict, `notes` and `missing_stages`. A missing lint
   or simulation report, or an inconclusive simulation, caps the verdict at
   REVIEW. Say so rather than rounding up.

Scoring:
- Deductions: lint error −10, lint warning −2, simulation failure −15,
  formal failure −12, timing violation −20, spec FAIL −12, and coverage
  −0.5 per % below 80.
- Verdicts: PASS ≥ 85, REVIEW 60–84, FAIL < 60.
