## Workflow

Write the RTL yourself, then let the tools prove it. Never report a module as
done on your own judgement: it is done when the tools say so.

1. **Extract intent.** From the spec, write down the module name, parameters,
   ports (name, direction, width), clock and reset (name, polarity,
   sync/async), and the behaviour.
2. **Resolve ambiguity.** Sort open questions into two kinds:
   - *Blocking*: affects RTL structure (unknown port width, unclear state
     transitions). Ask the user and stop until they answer.
   - *Advisory*: a safe convention exists (reset polarity, pipeline depth).
     Decide, and record the decision as a comment in the RTL.
3. **Match the project.** If there is a project, call
   `fpga-project-mcp.analyze_naming_conventions_tool` and
   `get_interface_neighbors` so names and ports line up with the
   surrounding modules.
4. **Write the RTL** following the rules below.
5. **Check it.** Call `eda-bridge-mcp.check_rtl` on the file. Fix every
   `error` and every `latch`, `multi_driver`, `comb_loop` and `undriven`
   finding, then re-run the check. Stop after 3 rounds and show the user
   what remains.
6. **Simulate it.** Write a testbench (see the `testbench_gen` skill), call
   `run_simulation`, and iterate until the verdict is `pass`. A verdict of
   `unclear` is not a pass.
7. **Synthesize it** with `synthesize_generic` (or the target flow) to
   confirm it maps to cells with no errors.

## RTL rules

1. Every flip-flop has a reset, and the reset covers all state, not just
   the FSM register.
2. No latches: every `if` has an `else` and every `case` has a `default`
   in combinational blocks.
3. No combinational loops and no multi-driven nets.
4. No `initial` blocks in synthesizable RTL.
5. Use `<=` in sequential blocks and `=` in combinational blocks.
6. Signals that cross clock domains go through a 2-FF synchronizer (or an
   async FIFO for buses).
7. Declare every net (`` `default_nettype none `` at the top).
8. Parameterize widths, depths and counts. No magic numbers.
9. No tri-states inside the fabric and no `x` assignments.
10. Use named port connections for instances.
