# LogPulse – Predictive Incident Intelligence

Bosch BGSW AI Hackathon, VIT Chennai, 7–8 Dec 2026.

LogPulse turns raw application and infrastructure logs into evidence-backed early warnings. Every anomaly links back to the exact log lines, templates and time windows that triggered it, and detection accuracy is measured against the datasets' own labels.

**Status:** architecture defined, code not started. Live status, architecture, decisions and results: [docs/PROJECT-CONTEXT.md](docs/PROJECT-CONTEXT.md).

## Day 1: multi-agent design (agents decide, tools compute, code gates)
```text
Goal -> Orchestrator agent (plans, checks the plan, replans)
  -> Parser agent (infers log layout, Drain3 templates, names templates) -> Parquet + DuckDB
  -> Log Analysis agent (picks detection strategy, runs detector tools, investigates top anomalies)
  -> Critic agent (re-checks every claim against evidence) -> code gate
  -> findings report + dashboard + agent trace -> human feedback -> memory
Evaluator tool: precision / recall / F1 against the datasets' labels.
Day 2: Correlation, Prediction and Advisor agents.
```

## Data
Datasets are not committed. Sources: [LogHub](https://github.com/logpai/loghub) and [AIT anomaly-detection-log-datasets](https://github.com/ait-aecid/anomaly-detection-log-datasets) (Landauer, Skopik & Wurzenberger, FSE 2024). Raw files go in `data/raw/` (gitignored).
