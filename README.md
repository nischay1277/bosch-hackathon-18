# LogPulse – Predictive Incident Intelligence

Bosch BGSW AI Hackathon, VIT Chennai, 7–8 Dec 2026.

LogPulse turns raw application and infrastructure logs into evidence-backed early warnings. Every anomaly links back to the exact log lines, templates and time windows that triggered it, and detection accuracy is measured against the datasets' own labels.

**Status:** architecture defined, code not started. Live status, architecture, decisions and results: [PROJECT-CONTEXT.md](PROJECT-CONTEXT.md).

## Day 1 pipeline
```text
LogHub / AIT datasets -> dataset adapter -> Ingest & Parse agent (Drain3 templates)
  -> SQLite -> features (per session / per time window)
  -> Log Analysis agent (5 detectors, vote, evidence IDs) -> evaluator (precision / recall / F1)
  -> summary (LLM over computed facts, checked by code; rules fallback) -> dashboard
```

## Data
Datasets are not committed. Sources: [LogHub](https://github.com/logpai/loghub) and [AIT anomaly-detection-log-datasets](https://github.com/ait-aecid/anomaly-detection-log-datasets) (Landauer, Skopik & Wurzenberger, FSE 2024). Raw files go in `data/raw/` (gitignored).
