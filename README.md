# LogPulse – Predictive Incident Intelligence

Bosch BGSW AI Hackathon, 7–8 Dec 2026.

LogPulse reads raw logs from six systems (HDFS, BGL, OpenSSH, Proxifier, HealthApp, Windows), finds anomalies,
and hands each incident to a team of agents. The agents **correlate** events, **predict** what comes next, and
**recommend** actions. A human approves every action, and every claim links back to log lines and evidence IDs.

**Principle:** agents decide, tools compute, code gates (every number, alert/evidence/action id, IP, date and time in agent text must appear in the tool facts; no "caused"; a number keeps its words; `agents/validator.py`), a human approves. An agent is used only where the next step
depends on what was just found, and it must prove its value with a number.

## Screenshots

**Live assistant** (HDFS logs replayed as if live; an incident opens by itself and the agent team investigates it)
![Live assistant investigating an incident](docs/screenshots/live-assistant.png)

| Overview | Systems at risk |
|---|---|
| ![Overview](docs/screenshots/overview.png) | ![Systems at risk](docs/screenshots/systems-at-risk.png) |
| **Evidence graph and root-cause candidate** | **Trends** (BGL as of 2 Aug 2005) |
| ![Evidence graph](docs/screenshots/evidence-graph.png) | ![Trends](docs/screenshots/trends.png) |

**Milestone 1 data exploration (HDFS)**
![HDFS dashboard](docs/screenshots/hdfs-dashboard.png)

## Pipeline

Six systems go through the same steps. Each keeps its own parser, thresholds and models; data is never pooled.

```mermaid
flowchart LR
    A[Raw logs<br/>6 systems] --> B[Adapter<br/>time, source, level, message]
    B --> C[Drain3<br/>event types]
    C --> D[(events.parquet)]
    D --> E[Sessions or<br/>time windows]
    E --> F[Count table]
    F --> G[Detectors<br/>+ LightGBM where labelled]
    G --> H[Alerts + evidence<br/>SHAP, counterfactual]
    H --> I[Agent team<br/>correlate, predict, recommend]
    I --> J{Code gate}
    J --> K[Findings]
    K --> L[Human approves<br/>or rejects]
    D --> M[Trends<br/>code only]
```

**Live assistant** (one dataset, HDFS):

```mermaid
flowchart LR
    A[Log replay] --> B[Detector<br/>rules + CatBoost early model]
    B --> C{Above the<br/>usual level?}
    C -- no --> D[Listed as normal]
    C -- yes --> E[Incident]
    E --> F[Supervisor]
    Q[Your question] --> F
    F --> G[Log analysis]
    F --> H[Correlation]
    F --> I[Prediction]
    F --> J[Recommendation]
    G & H & I & J --> K[Checks<br/>numbers, times, servers, wording]
    K --> L[You accept or reject]
```

![The live assistant's agent team and their tools](web/public/team/agent-team.svg)

## Agents

| Agent | Decides | Guardrail |
|---|---|---|
| Parser | log layout for an unknown format | tested on the first chunk; fallback adapter |
| Log Analysis | which anomalies and evidence to open; verdict + reason | Critic + code gate; **cannot lower severity on its own** (measured: it removed 2 of 15 real BGL anomalies) |
| Correlation | which event pairs to test as "A precedes and predicts B" | Critic: cause first, Granger p < 0.01, lift ≥ 1.5; one retry with reasons |
| Prediction | what to watch for next; whether to escalate | watch list only from accepted links or the incident; escalation must match the risk tool |
| Advisor | runbook searches; which actions fit | BM25 abstains when weak; actions only from runbooks; past rejections withheld (feedback memory) |
| Orchestrator (chat) | which tools answer a question, or delegate to the incident team | unseen anomaly IDs refused; numbers gated |
| Team chat supervisor | which of the specialists answer; a pasted log line goes to the **Log lookup** specialist (event type, how common, verdict, the alert it falls in) and the chat then stays on that alert | code routes pasted lines; numbers gated |
| Critic | accept / reject / send back (rules) | — |

All of it runs in LangGraph with SQLite checkpoints. Actions wait at a LangGraph `interrupt` for human approval, and
every decision goes to an append-only log. The **on-call replay** runs the whole loop on past logs by itself: it
triggers investigations, groups duplicates, and fills an approval inbox. Every agent has a rules path, so the app
works with no LLM. Models run locally on Ollama: llama3.2 for fast steps, qwen2.5:7b for multi-step agents. The one
exception is optional: the live assistant can be switched to a hosted model (below).

## Measured results (details and method: [docs/PROJECT-CONTEXT.md](docs/PROJECT-CONTEXT.md) §9)

| What | Result |
|---|---|
| HDFS anomaly detection (real labels, chronological test) | LightGBM F1 0.9967 |
| BGL anomaly detection (real labels) | LightGBM F1 0.5469, MCC 0.4398 |
| Unlabelled systems (SYNTHETIC injected anomalies) | detection / false-positive rate: OpenSSH 0.91 / 0.026 · HealthApp 0.775 / 0.037 · Proxifier 0.785 / 0.07 · Windows 0.51 / 0.13 |
| BGL risk, next 60 min | PR-AUC 0.21 vs base rate 0.137; 34 of 123 alert onsets warned, median lead 50 min |
| Incident agents (qwen2.5:7b vs rules, OpenSSH) | links kept 18/24 vs 13/24; watch list came true 0.60 vs base 0.28 (rules 0.83 vs 0.59) |
| Root cause with an evidence graph (stretch) | per alert: event types joined by kept links; ranked by links it starts × earliness; BGL demo alert → "Node Card Not Functional" (starts 2 of 4 links, appeared first). A candidate, not proof (`logpulse/xai/rootcause.py`) |
| Rerun check (determinism) | detection run twice on all 6 systems: 0 rows differ, identical hashes (BGL 116 s, HDFS 130 s; `logpulse/eval/rerun_diff.py`) |
| Team chat eval, 4 categories (qwen2.5:7b, 209 s; `logpulse/eval/team_eval.py`) | trick questions 5/5 (made-up alert id, unknown system, false premise, "what caused", unseen IP: nothing invented; the gate blocked the LLM twice when it repeated a made-up id and a made-up date) · no peeking at the future 7/7 (correlation reads only minutes before the alert; BGL risk features rebuilt with the log cut at T are identical at T) · follow-up memory 6/6 · LLM-off parity 5/5 (same findings with the AI on and off) |
| Why an alert fired (SHAP + counterfactual) | any alert flagged by LightGBM or IsolationForest, in the website's Evidence graph page; BGL demo alert: top feature "PrepareForService shutting down" share +2.05; set it to the training median → score 0.00041 vs threshold 0.00775, back to normal (`logpulse/xai/explain.py`) |

What did not work is reported too: per-midplane prediction, precursor events and HDFS early warning
(`logpulse/eval/predict_framings/`), and agent downgrades (now human-only).

## Live assistant and trends

**Live assistant** (website: Milestone 4 → 2). Replays the HDFS log, labels problems normal or anomaly, opens incidents
and lets a supervisor and four agents investigate; you can also ask it questions and accept or reject its actions. The
code is in `logpulse/livebot/` (from the team's one-dataset build, [pavithra2870/LogPulse](https://github.com/pavithra2870/LogPulse)),
served by the same API under `/api/livebot`. It needs two files that are too large for git:
`data/external/HDFS_v1/HDFS.log` (the unzipped HDFS_v1 log) and `data/processed/hdfs/live.db`
(build it with `python -m logpulse.livebot.prepare`). Pick the model in `.env`, then restart the API:

| `LIVEBOT_LLM` | Model | Notes |
|---|---|---|
| `ollama` (default) | `LIVEBOT_OLLAMA_MODEL`, default `qwen2.5:7b` | local; on a 4 GB GPU an investigation took about 3 minutes with `qwen3.5:4b` |
| `groq` | hosted | needs `GROQ_API_KEYS`; server IPs are masked, other log facts are sent to Groq |
| `off` | none | every answer is worded by code |

Its early-warning model (first 60 s of a block) scored precision 0.953 and recall 0.824 on 115,013 test blocks in the
one-dataset build (`data/processed/hdfs/agent/models.json`; not re-run here, and no lead time was measured).

**Trends** (website: Dashboard → Trends). Errors, warnings, timeouts and restarts over time for all six systems, each
marked rising, steady or falling, with an "as of" slider that hides everything later. Code only, no model
(`logpulse/detect/trends.py`). It describes what is building up; it is not a forecast.

## Setup

Python 3.12 and Node 20.

```powershell
python -m venv .venv
.venv\Scripts\python -m pip install -r requirements.lock
cd web; npm install; cd ..
```
Copy `.env.example` to `.env` (optional: with no `.env`, the six-system agents use their rules path).

## Run

```powershell
.venv\Scripts\streamlit run logpulse/ui/app.py --server.address 127.0.0.1
```
Run it from the repo root so `.streamlit/config.toml` (theme, font) loads. It opens in a **simple view** for non-technical readers: Overview (one-line headline, a card per system, recent agent activity) → Investigate an alert (the agents' result as a plain story: what happened, how it unfolded, what to expect, what we recommend, approve/reject) → Autopilot (on call) → Ask LogPulse → How it works. The **Technical detail** switch (top right) adds model names, tests, evidence ids, graphs and the Anomalies, Systems, Try 10 logs and Agent trace tabs. The look follows the team's OpenPath "Pulli" design system (flat fills, status as words: red High, amber Medium, green Low; Geist font, OFL licence in `logpulse/ui/static/`). Evaluations:
```powershell
.venv\Scripts\python -m logpulse.eval.incident_eval --n 6
```
```powershell
.venv\Scripts\python -m logpulse.eval.team_eval
```
```powershell
.venv\Scripts\python -m pip install pytest
.venv\Scripts\python -m pytest -q tests
```
Some tests read the raw log archives and fail without them.
Config: `.env` (`LLM_MODEL`, `LLM_MODEL_REASONING`; empty = rules path). Architecture: [docs/ARCHITECTURE-V3.md](docs/ARCHITECTURE-V3.md).
Demo script: [docs/DEMO-BRIEF-M3.md](docs/DEMO-BRIEF-M3.md).

**Website (React, version B)**: the same backend behind a React UI. Start the API, then the site, and open http://localhost:5173:
```powershell
.venv\Scripts\python -m logpulse.api.web
```
```powershell
cd web; npm run dev
```
Pages: Overview · Live run: Milestones 1 → 4 (example logs through every step, live) · Milestone 1 (OpenStack and HDFS data-exploration dashboards: overview, log format, explore, funnel, anomalies, lifecycle/DataNodes, data quality, log explorer, pipeline) · Milestone 3 (Try 10 log lines, Correlation, Prediction, Forecasting, Evidence graph) · Milestone 4 · Advisor (chatbot, detailed chatbot workflow) · Systems at risk · Trends ·
Serious alerts · Raw line → alert · How the agents work. Details: [web/README.md](web/README.md).

**Docker** (one container: the API serves the built website and all read tools). Run from WSL, in the repo folder:
```bash
docker compose up -d --build
```
Open http://localhost:8010 (`LOGPULSE_PORT=8020 docker compose up -d` if the dev API already uses 8010). `data/` and `artifacts/` are
mounted read-only, the raw archives at `/raw` (`LOGPULSE_RAW_HOST`, default `/mnt/d/data-bosch/BGSW`), and chats go to the
`logpulse-runs` volume. The LLM is off (rules path) unless `OLLAMA_HOST` reaches an Ollama that listens on 0.0.0.0. Image: 1.6 GB
(python:3.12-slim + requirements.lock; the site is built in a node:20 stage). Tested: health, site, alerts, 10-line run,
evidence graph (4 nodes, root "Node Card Not Functional" on the BGL demo alert), chat answer on the rules path.

**Terminal:** run any log lines through Milestones 1-4 and print every step (cheat sheet: [docs/DEMO-TERMINAL.md](docs/DEMO-TERMINAL.md)):
```powershell
.venv\Scripts\python -m logpulse.cli lines --sample bgl
```
`--file docs\samples\hdfs.log --pick 10` picks random lines from a file; `--text "<line>"` takes typed lines; no option = paste.

MCP server (the same read tools for any MCP client; stdio, no extra package):
```powershell
.venv\Scripts\python -m logpulse.mcp.server
```
Client config: `{"command": "<repo>/.venv/Scripts/python.exe", "args": ["<repo>/logpulse/mcp/server.py"]}`.
Set `LOGPULSE_TOOLS=mcp` to make the Orchestrator agent call its tools through it.

## Data
Raw logs are not committed. The pipeline's outputs are: `data/processed/<system>/` (parsed events, event types, windows, counts, alerts, evidence; Parquet + JSON) and `artifacts/<system>/` (frozen Drain3 parser, thresholds, trained detectors and risk model), about 310 MB, so the app and the tests run without re-running the pipeline. Sources: [LogHub](https://github.com/logpai/loghub) and [AIT anomaly-detection-log-datasets](https://github.com/ait-aecid/anomaly-detection-log-datasets) (Landauer, Skopik & Wurzenberger, FSE 2024). Raw archives are streamed in place from `LOGPULSE_RAW` (default `D:\data-bosch\BGSW`).
