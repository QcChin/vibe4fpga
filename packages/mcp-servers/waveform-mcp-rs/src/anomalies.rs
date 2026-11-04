//! detect_anomalies — deterministic waveform anomaly detection.
//!
//! Pipeline:
//!   1. Optional signal whitelist (clocks always kept).
//!   2. L1 + L3 compression → signal_events + metadata summary + narrative.
//!   3. Clock period + clock signal inference.
//!   4. Five detectors run concurrently (glitch, X/Z, CDC, AXI, handshake timeout).
//!
//! No LLM is called. The host agent receives the anomaly list plus a
//! token-budgeted event narrative and does its own root-cause reasoning.

use crate::compressor::compress_for_llm;
use crate::detectors::run_all_detectors;
use crate::parser::WaveformMeta;
use serde_json::{json, Map, Value};

const CHARS_PER_TOKEN: usize = 4;

pub struct AnomalyInput {
    pub axi_prefix: String,
    pub token_budget: usize,
    pub signal_whitelist: Option<Vec<String>>,
}

impl Default for AnomalyInput {
    fn default() -> Self {
        AnomalyInput {
            axi_prefix: String::new(),
            token_budget: 4000,
            signal_whitelist: None,
        }
    }
}

/// Infer clock period (ns) + clock signal names from the compressed events.
fn detect_clock(signal_events: &Map<String, Value>) -> (f64, Vec<String>) {
    let mut clock_period_ns = 10.0;
    let mut clock_names: Vec<String> = Vec::new();
    for (name, events_val) in signal_events {
        if !name.to_lowercase().contains("clk") {
            continue;
        }
        let events = match events_val.as_array() {
            Some(a) if a.len() > 10 => a,
            _ => continue,
        };
        let mut rising: Vec<f64> = Vec::new();
        for i in 1..events.len() {
            let prev = events[i - 1].get("value").and_then(|v| v.as_str()).unwrap_or("");
            let cur = events[i].get("value").and_then(|v| v.as_str()).unwrap_or("");
            if (prev == "0" || prev == "x") && cur == "1" {
                rising.push(events[i].get("time").and_then(|v| v.as_f64()).unwrap_or(0.0));
            }
        }
        if rising.len() >= 2 {
            let span = rising.last().unwrap() - rising.first().unwrap();
            clock_period_ns = span / (rising.len() - 1) as f64;
            clock_names.push(name.clone());
        }
    }
    (clock_period_ns, clock_names)
}


/// Truncate on a char boundary so multi-byte names never panic.
fn truncate_chars(s: &str, max_chars: usize) -> (String, bool) {
    if s.chars().count() <= max_chars {
        return (s.to_string(), false);
    }
    (s.chars().take(max_chars).collect(), true)
}

pub async fn run(meta: &WaveformMeta, input: AnomalyInput) -> Value {
    // Step 1 — optional whitelist on signal set BEFORE compression.
    let meta_for_compress: WaveformMeta = if let Some(whitelist) = input.signal_whitelist.as_ref() {
        let allow: std::collections::HashSet<&String> = whitelist.iter().collect();
        let mut filtered = std::collections::HashMap::new();
        for (n, s) in &meta.signals {
            if allow.contains(n) || s.is_clock() {
                filtered.insert(n.clone(), s.clone());
            }
        }
        WaveformMeta {
            format: meta.format.clone(),
            file_path: meta.file_path.clone(),
            duration_ns: meta.duration_ns,
            signals: if filtered.is_empty() {
                meta.signals.clone()
            } else {
                filtered
            },
        }
    } else {
        meta.clone()
    };

    let compressed = compress_for_llm(&meta_for_compress, "", input.token_budget);
    let (clock_period_ns, clock_names) = detect_clock(&compressed.signal_events);

    let anomalies = run_all_detectors(
        compressed.signal_events.clone(),
        clock_period_ns,
        clock_names.clone(),
        input.axi_prefix.clone(),
        100,
    )
    .await;

    let anomaly_dicts: Vec<Value> = anomalies
        .iter()
        .enumerate()
        .map(|(i, a)| a.to_json_with_index(i))
        .collect();
    let error_count = anomalies.iter().filter(|a| a.severity == "error").count();
    let warning_count = anomalies.iter().filter(|a| a.severity == "warning").count();

    let char_budget = input.token_budget.saturating_mul(CHARS_PER_TOKEN);
    let (event_narrative, narrative_truncated) =
        truncate_chars(&compressed.event_narrative, char_budget);

    json!({
        "anomaly_count":       anomalies.len(),
        "error_count":         error_count,
        "warning_count":       warning_count,
        "anomalies":           anomaly_dicts,
        "clock_period_ns":     clock_period_ns,
        "clock_signals":       clock_names,
        "metadata_summary":    compressed.metadata_summary,
        "event_narrative":     event_narrative,
        "narrative_truncated": narrative_truncated,
        "summary": format!(
            "{} error(s), {} warning(s) detected",
            error_count, warning_count
        ),
    })
}

#[cfg(test)]
mod tests {
    use super::*;
    use crate::parser::{SignalTrace, WaveformMeta};

    fn meta_with_glitch() -> WaveformMeta {
        let mut signals = std::collections::HashMap::new();
        // clock — clean 100 MHz
        let clk: Vec<(f64, String)> = (0..40)
            .map(|i| (i as f64 * 5.0, if i % 2 == 0 { "0" } else { "1" }.into()))
            .collect();
        signals.insert(
            "tb.clk".to_string(),
            SignalTrace {
                name: "tb.clk".into(),
                width: 1,
                scope: "tb".into(),
                tv: clk,
            },
        );
        // glitching data signal
        signals.insert(
            "tb.data".to_string(),
            SignalTrace {
                name: "tb.data".into(),
                width: 1,
                scope: "tb".into(),
                tv: vec![
                    (0.0, "0".into()),
                    (10.0, "1".into()),
                    (12.0, "0".into()),
                    (100.0, "0".into()),
                ],
            },
        );
        WaveformMeta {
            format: "vcd".into(),
            file_path: "test.vcd".into(),
            duration_ns: 200.0,
            signals,
        }
    }

    #[tokio::test(flavor = "current_thread")]
    async fn detects_glitch_deterministically() {
        let meta = meta_with_glitch();
        let result = run(&meta, AnomalyInput::default()).await;
        assert!(result["anomaly_count"].as_u64().unwrap_or(0) >= 1);
        let anomalies = result["anomalies"].as_array().unwrap();
        assert!(anomalies.iter().any(|a| {
            a.to_string().to_lowercase().contains("glitch")
        }));
        assert_eq!(anomalies[0]["index"], json!(0));
        assert!(result.get("llm_analysis").is_none());
        assert!(!result.to_string().to_lowercase().contains("llm"));
    }

    #[tokio::test(flavor = "current_thread")]
    async fn reports_clock_and_context() {
        let meta = meta_with_glitch();
        let result = run(&meta, AnomalyInput::default()).await;
        assert_eq!(result["clock_signals"], json!(["tb.clk"]));
        assert!((result["clock_period_ns"].as_f64().unwrap() - 10.0).abs() < 1e-6);
        assert!(!result["metadata_summary"].as_str().unwrap().is_empty());
    }

    #[tokio::test(flavor = "current_thread")]
    async fn narrative_respects_token_budget() {
        let meta = meta_with_glitch();
        let input = AnomalyInput { token_budget: 1, ..Default::default() };
        let result = run(&meta, input).await;
        assert!(result["event_narrative"].as_str().unwrap().chars().count() <= 4);
    }
}
