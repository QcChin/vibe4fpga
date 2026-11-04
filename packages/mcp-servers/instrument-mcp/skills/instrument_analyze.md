## Workflow

1. Get the simulation reference as numbers. Call
   `waveform-mcp-rs.extract_signal_events` on the VCD for the signal, then
   convert the values to numbers. instrument-mcp does not parse VCD.
2. Get the measurement:
   - from a CSV export with `read_csv_waveform`;
   - or live with `capture_live_waveform`, which needs a VISA driver.
3. Call `analyze_instrument_diff`. It cross-correlates the two waveforms to
   align them, then sorts each difference into one of three classes:
   - *expected* physical effects: overshoot, frequency deviation, noise;
   - *suspicious*: systematic offset, nonlinear drift;
   - *anomalous*: missing events, amplitude errors.
4. Focus on the suspicious and anomalous findings. For each one, decide
   whether it is an RTL bug, a constraint problem or a board/PCB issue, and
   name the next measurement that would tell those apart.
