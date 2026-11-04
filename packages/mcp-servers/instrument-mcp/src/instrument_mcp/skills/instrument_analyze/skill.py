"""InstrumentAnalyze Skill — sim vs. real-measurement root cause attribution.

Flow:
  1. Load measurement waveform (CSV or SCPI live)
  2. Load simulation reference (arrays, or a time_ns,value CSV)
  3. Time-domain alignment via cross-correlation
  4. Classify differences into 7 categories (pure numpy, no LLM):
     overshoot / dc_offset / noise / drift / phase / amplitude / unknown
  5. Return a structured report; root-cause reasoning is left to the agent host
"""

from __future__ import annotations

import csv as csv_mod
from typing import Any

from vibe4fpga_platform import scratch_file

from .classifier import enrich_findings, summarize_findings


def _load_measurement(
    meas_file: str | None,
    scpi_resource: str | None,
    meas_channel: int,
    meas_vendor: str,
    timeout_ms: int,
) -> dict:
    """Load a measurement waveform from CSV or SCPI live capture.

    When a ``scpi_resource`` is given, the live capture result is written to a
    platform-managed scratch CSV so downstream code paths that expect a file
    on disk (e.g. the aligner) keep working on Windows without touching ``/tmp``.
    """
    # Prefer SCPI live capture when a resource string is supplied.
    if scpi_resource:
        try:
            from ...readers.scpi import capture_waveform
        except ImportError as exc:
            return {"error": f"SCPI reader unavailable: {exc}"}

        result = capture_waveform(
            scpi_resource, channel=meas_channel, timeout_ms=timeout_ms
        )
        if "error" in result:
            return result

        # Persist to a scratch CSV so callers can subsequently feed it to the
        # aligner; cleanup is handled automatically at process exit.
        csv_path = scratch_file(".csv")
        with csv_path.open("w", newline="", encoding="utf-8") as fh:
            writer = csv_mod.writer(fh)
            for t_ns, v in zip(result["time_ns"], result["voltage_v"]):
                writer.writerow([t_ns, v])
        result["source_csv"] = str(csv_path)
        return result

    if not meas_file:
        return {"error": "No measurement source provided (meas_file or scpi_resource)"}

    try:
        from ...readers.generic import read_csv_auto
        from ...readers.rigol import read_rigol_csv
    except ImportError as exc:
        return {"error": f"CSV reader unavailable: {exc}"}

    if meas_vendor == "rigol":
        return read_rigol_csv(meas_file, channel=f"CH{meas_channel}")
    if meas_vendor == "auto":
        try:
            with open(meas_file, "r", errors="replace") as f:
                head = f.read(256)
            if "#Model" in head or "#Channel" in head or "#SampleRate" in head:
                return read_rigol_csv(meas_file, channel=f"CH{meas_channel}")
        except OSError:
            pass
    return read_csv_auto(meas_file, channel=meas_channel - 1)


def _load_sim_signal(sim_file: str, sim_signal: str) -> dict:
    """Load the simulation reference as a ``time_ns,value`` CSV.

    VCD/FST files are not parsed here: extract the signal with
    ``waveform-mcp-rs.extract_signal_events`` and pass the values as arrays,
    or export them to CSV first.
    """
    if sim_file.lower().endswith((".vcd", ".fst")):
        return {
            "error": (
                "VCD/FST input is not parsed by instrument-mcp. Use "
                "waveform-mcp-rs `extract_signal_events` for "
                f"'{sim_signal}' and pass the values as simulation_data, "
                "or export a time_ns,value CSV."
            )
        }
    from ...readers.generic import read_csv_auto
    data = read_csv_auto(sim_file, channel=0)
    if "error" in data:
        return data
    return {"sim_time_ns": data["time_ns"], "sim_voltage": data["voltage_v"]}


async def run(
    meas_file:        str | None = None,
    sim_file:     str | None = None,
    sim_signal:       str        = "",
    meas_channel:     int        = 1,
    meas_vendor:      str        = "auto",
    scpi_resource:    str | None = None,
    clock_period_ns:  float      = 10.0,
    timeout_ms:       int        = 10000,
    alignment:        dict[str, Any] | None = None,
    diff_findings:    list[dict] | None = None,
) -> dict:
    """Run the InstrumentAnalyze skill end-to-end.

    Typical invocation paths:

    * **Pre-classified** — caller already ran ``align_with_simulation`` and
      ``classify_differences_tool`` and passes ``alignment`` + ``diff_findings``.
      Only the report stage runs.
    * **From files** — caller passes ``meas_file`` (or ``scpi_resource``)
      together with ``sim_file`` + ``sim_signal``. The skill runs the full
      load → align → classify → attribute pipeline in-process. Requires the
      simulation reference as a CSV (VCD is extracted via waveform-mcp-rs).

    Args:
        meas_file:       Path to oscilloscope CSV export.
        sim_file:        Path to a ``time_ns,value`` CSV simulation reference.
        sim_signal:      Label for the simulated signal.
        meas_channel:    Oscilloscope channel (1-based).
        meas_vendor:     CSV vendor hint ("auto" | "rigol" | "generic").
        scpi_resource:   VISA resource for live capture (overrides meas_file).
        clock_period_ns: Clock period for difference analysis context.
        timeout_ms:      SCPI capture timeout (ignored for file-based loads).
        alignment:       Pre-computed alignment result (skip load/align stages).
        diff_findings:   Pre-computed classifier output (skip load/align/classify).

    Returns:
        {
            "alignment":     {...} or {"error": "..."},
            "diff_findings": [{diff_type, classification, evidence, suggestion}],
            "summary":       {total_findings, by_classification, overall},
            "report_md":     str,
        }
    """
    # ── Steps 1–3: Load + align (only if caller didn't pre-compute) ──────────
    if alignment is None:
        meas = _load_measurement(
            meas_file,
            scpi_resource,
            meas_channel,
            meas_vendor,
            timeout_ms,
        )
        if "error" in meas:
            alignment = meas
        elif sim_file:
            sim = _load_sim_signal(sim_file, sim_signal)
            if "error" in sim:
                alignment = sim
            else:
                from ...aligner import cross_correlate_align
                alignment = cross_correlate_align(
                    sim_time_ns=sim["sim_time_ns"],
                    sim_voltage=sim["sim_voltage"],
                    meas_time_ns=meas["time_ns"],
                    meas_voltage=meas["voltage_v"],
                )
        else:
            alignment = {"error": "No simulation reference provided — nothing to align against"}

    # ── Step 4: Classify differences (only if caller didn't pre-compute) ─────
    if diff_findings is None:
        diff_findings = []
        if alignment and "diff_v" in alignment and "error" not in alignment:
            # Defer import to avoid pulling the full server module at import time.
            from ...server import classify_differences_tool
            diff_findings = await classify_differences_tool(
                diff_v=alignment["diff_v"],
                time_ns=alignment["time_ns"],
                sim_v=alignment["sim_v_aligned"],
                meas_v=alignment["aligned_meas_v"],
                clock_period_ns=clock_period_ns,
            )

    findings = enrich_findings(diff_findings or [])
    summary = summarize_findings(findings)
    finding_dicts = [f.to_dict() for f in findings]

    # ── Step 6: Build Markdown report ────────────────────────────────────────
    report_lines = [
        "## InstrumentAnalyze Report",
        "",
        f"**Signal:** `{sim_signal or 'unknown'}`  |  "
        f"**Overall:** {summary['overall'].upper()}",
        "",
        "### Alignment",
        f"- Time offset: **{(alignment or {}).get('offset_ns', 'N/A')} ns**",
        f"- Correlation: **{(alignment or {}).get('correlation_peak', 'N/A')}**",
        "",
        "### Difference Summary",
        f"- Expected:   {summary['by_classification'].get('expected', 0)}",
        f"- Suspicious: {summary['by_classification'].get('suspicious', 0)}",
        f"- Anomalous:  {summary['by_classification'].get('anomalous', 0)}",
    ]

    anomalous = [f for f in finding_dicts if f.get("classification") != "expected"]
    if anomalous:
        report_lines += ["", "### Findings needing investigation"]
        for item in anomalous:
            report_lines.append(
                f"- **{item.get('diff_type', '?')}** ({item.get('classification')}): "
                f"{item.get('suggestion', '')}"
            )

    return {
        "alignment":     alignment or {},
        "diff_findings": finding_dicts,
        "summary":       summary,
        "report_md":     "\n".join(report_lines),
    }
