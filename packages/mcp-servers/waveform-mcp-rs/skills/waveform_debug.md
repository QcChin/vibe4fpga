## Workflow

1. Call `waveform-mcp-rs.detect_anomalies` on the VCD/FST. Pass `axi_prefix`
   to enable the AXI checks and `signals` to narrow the search. It returns
   detector findings, the inferred clock and a compressed event narrative,
   cut to fit `token_budget`.
2. For every anomaly, use `extract_signal_events` to look at the window
   around `time_ns`, and `map_signal_to_rtl` to find the driving code.
3. Explain the root cause from the waveform evidence and the RTL. Quote times
   and values. Then propose a specific RTL change.
4. Re-run the simulation after the fix and run `detect_anomalies` again to
   confirm the anomaly is gone.

The detectors cover:
- glitches shorter than half a clock period;
- X/Z values that persist after reset;
- CDC: unsynchronized multi-domain toggling;
- AXI valid/ready protocol violations;
- handshake stalls.

Anything else, such as wrong data values, needs you to compare the events
against the expected behaviour.
