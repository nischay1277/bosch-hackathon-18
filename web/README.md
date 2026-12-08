# LogPulse dashboard, version B (React)

Same backend as the Streamlit app (version A, `logpulse/ui/app.py`). The look (theme, sidebar, cards, chat layout)
comes from our second team repo; the pages are rewritten for our 6 systems and our team chat (`logpulse/agents/team.py`).

## Run (two terminals, from the repo root)

```powershell
.venv\Scripts\python -m logpulse.api.web        # API on http://127.0.0.1:8010
```

```powershell
cd web; npm install; npm run dev                # UI on http://127.0.0.1:5173
```

Needs Node 18+. Ollama is optional: with `LLM_MODEL` unset every answer is worded by code.

## Pages (kept short for presenting: a flowchart, two lines, one result, one plot)

| Sidebar | What it shows | API |
|---|---|---|
| Overview | Milestone 3 in one flowchart, four one-line points, which AI model runs where | `GET /api/llm` |
| Milestone 1 · OpenStack / HDFS dashboard | the team's Milestone 1 data exploration, 9 pages per dataset (overview, log format, explore, funnel, early anomalies / failures, VM lifecycle / DataNodes, data quality, log explorer, pipeline); pages in `src/m1/`, data from `data/processed/openstack/` and `data/processed/hdfs/` | `GET /api/m1/section/{name}`, `/api/m1/hdfs/section/{name}`, `/api/m1/logs`, `/api/m1/hdfs/logs`, `/api/m1/vm/{id}` (`logpulse/api/m1.py`) |
| Live run: Milestones 1 → 4 | one click on an example (10 real lines from a serious alert; fixed seed, so the same lines every time) runs every step live, grouped by milestone: read + detect the system, system profile, parse (masked message → event type) · log analysis, SHAP + counterfactual · correlation, prediction, forecasting · recommendation (Milestone 4); each step shows the time it finished | `GET /api/sample/{system}?kind=alert&seed=N`, `POST /api/live` (server-sent events, one per stage) |
| 0 · Try 10 log lines | paste lines or pick 10 real ones (from a serious alert, or random); runs parser, log analysis, correlation, prediction, forecasting, recommendation and shows each agent's output | `GET /api/sample/{system}?kind=alert\|random`, `POST /api/run10` |
| 1 · Correlation / 2 · Prediction / 3 · Forecasting | one page each: flowchart, two-line explanation, the result on a real alert, one plot | `GET /api/m3/{system}/{alert}`, `GET /api/examples` |
| 4 · Evidence graph | one alert's event types joined by the links the Critic kept; root-cause candidate ranked by links it starts × earliness; click a box for its evidence (count vs expected, first raw line); "Why the detector flagged it": SHAP bars + counterfactual | `GET /api/graph/{system}/{alert}` (`?lines=1` adds the raw lines), `GET /api/explain/{system}/{alert}` |
| 5 · Ask the chatbot | team chat; streams the supervisor's choice, each specialist's card, then the checked answer; Approve / Reject. Paste log lines (Shift+Enter for new lines) to get a **Log lookup** card: system, event type, how common, verdict and the alert they fall in; follow-ups stay on that alert. "AI wording" off = code-only answers | `POST /api/chats/{id}/stream` |
| Raw line → alert | one line step by step (header split, masking, Drain3 event type) and the log analysis verdict with the detectors that fired | `POST /api/run10` with `upto: "log_analysis"` |
| 6 · Detailed chatbot workflow (one dataset) | the full chatbot workflow on one dataset (HDFS replayed live): flow, agent team figure, who the supervisor sends, each agent's loop, one incident end to end, 6 systems vs one dataset | none (static) |
| Systems at risk, Serious alerts, How the agents work | whole-log view per system, alert list, architecture flowcharts | `GET /api/systems/{system}`, `GET /api/alerts/{system}` |

## AI models
Ollama on the laptop: `qwen2.5:7b` (chatbot supervisor + writer, incident agents) and `llama3.2` (parser agent, orchestrator,
log analysis agent, naming). Groq: used for the single-dataset chatbot (the HDFS live assistant), not in this build.

## Plots
Hand-built SVG (`src/plots.jsx`), no chart package. Correlation: A and B per minute around the alert. Prediction: risk score
12 h either side, with real labelled alerts as dots (BGL). Forecasting: the watched event per minute after the alert with the
forecast window shaded. Colours A = #c4931f, B = #a8481f were checked with a colour-blind palette validator on the page
background; contrast is low for A, so every plot has a legend, labels and a table next to it.
