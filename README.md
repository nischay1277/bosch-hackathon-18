# LogPulse – Predictive Incident Intelligence

Bosch BGSW AI Hackathon, 7–8 Dec 2026.

LogPulse reads raw logs from six systems (HDFS, BGL, OpenSSH, Proxifier, HealthApp, Windows), finds anomalies,
and hands each incident to a team of agents. The agents **correlate** events, **predict** what comes next, and
**recommend** actions. A human approves every action, and every claim links back to log lines and evidence IDs.

**Principle: agents decide, tools compute, code gates, a human approves.** The code gate (`agents/validator.py`)
checks that every number, alert / evidence / action id, IP, date and time in agent text appears in the tool facts, that
no "caused" wording slips in, and that each number keeps its words. An agent is used only where the next step depends
on what was just found, and it must prove its value with a number.

**Contents:** [Screenshots](#screenshots) · [Milestones 1 to 4](#milestones-1-to-4) · [Pipeline](#pipeline) ·
[Agents](#agents) · [Measured results](#measured-results) · [Live assistant and trends](#live-assistant-and-trends) ·
[Setup](#setup) · [Run](#run) · [Testing](#testing) · [Repository layout](#repository-layout) · [Data](#data) ·
[Responsible AI and known limits](#responsible-ai-and-known-limits) · [Documentation](#documentation) · [Credits](#credits)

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

## Milestones 1 to 4

What we built for each milestone, where the code is, and where to see it.

| Milestone | What we built | Main code | See it |
|---|---|---|---|
| **1 · Setup & exploration** | 6 adapters (header split); Drain3 event types learned on the train period, then frozen; `profile.json` per system; sessions / windows + baselines; Parser agent; OpenStack + HDFS data-exploration dashboards; trends over time | `logpulse/ingest/`, `logpulse/detect/features.py`, `logpulse/agents/parser_agent.py`, `logpulse/api/m1.py`, `web/src/m1/`, `logpulse/detect/trends.py` | Website → Milestone 1 pages, Dashboard → Trends; terminal → `cli lines` |
| **2 · Anomaly detection + Log Analysis agent** | D1 new event type, D2 count-mix distance, D3 robust spike, D5 IsolationForest, LightGBM on HDFS/BGL; severity vote; evidence (raw line ranges); SHAP + counterfactual; Log Analysis agent → Critic → code gate | `logpulse/detect/`, `logpulse/xai/explain.py`, `logpulse/agents/log_analysis.py`, `logpulse/agents/validator.py` | Website → Live run (Milestone 2 section), Serious alerts, Raw line → alert |
| **3 · Correlation + prediction** | incident timeline; lagged-link tool (Granger + lift); Correlation agent with a Critic; prediction tool + agent; forecasts checked against the real log; evidence graph with root-cause ranking | `logpulse/xai/timeline.py`, `logpulse/xai/causal.py`, `logpulse/xai/rootcause.py`, `logpulse/detect/predict.py`, `logpulse/agents/incident.py` | Website → Milestone 3 (Correlation, Prediction, Forecasting, Evidence graph) |
| **4 · Advisor** | 12 runbooks; BM25 search that abstains when evidence is weak; Advisor agent; approvals via LangGraph `interrupt`; team chat (supervisor + 4 specialists + code review + memory); MCP server; live HDFS assistant (replay, incidents, supervisor + 4 agents) | `knowledge/runbooks/`, `logpulse/agents/runbooks.py`, `logpulse/agents/team.py`, `logpulse/mcp/`, `logpulse/livebot/` | Website → Milestone 4 · Advisor (1 chatbot, 2 live assistant + detailed workflow), Systems at risk |

The **Live run** page (and `python -m logpulse.cli lines` in a terminal) pushes 10 real log lines through all four
milestones in one go, stage by stage.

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

- **One bundle per system** (`artifacts/<system>/`): frozen parser state, thresholds, trained detectors and risk model.
  Every tool takes `dataset=` and loads only that bundle.
- **Single writer:** only the pipeline writes Parquet; agents, API and UI open DuckDB read-only.
- **Deterministic:** fixed Drain3 config, `random_state=42`, thresholds chosen on validation then frozen,
  `anomaly_id = hash(dataset, unit, start, end, detectors)`; a rerun diffs to zero (measured below).
- **No peeking:** agents see nothing after an alert ends; correlation history stops at the alert end.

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

## Measured results

Details and method: [docs/PROJECT-CONTEXT.md](docs/PROJECT-CONTEXT.md) §9. Thresholds are chosen on validation and
frozen; the test split is never used for tuning.

### Parsing

| System | Lines | Header split | Event types (learned + new later) | Parse time |
|---|---|---|---|---|
| HDFS | 11,175,629 | 100% | 43 + 3 | 161.1 s |
| BGL | 4,747,963 | 99.274% | 354 + 806 | 79.9 s |
| Windows | 2,000,000 | 100% | 363 + 53 | 71.3 s |
| HealthApp | 253,395 | 100% | 172 + 31 | 3.1 s |
| OpenSSH | 655,147 | 100% | 43 + 5 | 9.4 s |
| Proxifier | 21,329 | 99.958% | 23 + 17 | 0.6 s |

Parser accuracy against the official HDFS templates (first 500,000 lines): grouping 0.7847, parsing 0.785.

### Data dashboard findings (Milestone 1: OpenStack and HDFS)

| | OpenStack | HDFS |
|---|---|---|
| Log lines | 207,820 | 11,175,629 |
| Tracked | 2,069 VMs | 575,061 blocks on 203 servers |
| Real failures | 4 VMs | 16,838 blocks (2.9%) |
| Best rule | a boot step is too slow | risky event, or missing copies |
| Failures caught by the rule | 4 of 4 | 6,668 of 6,668 (test half) |
| Alarms that were real | 4 of 5 (80%) | 80.2% |

- **OpenStack:** the failure run has 0 error lines; the failed VMs took 22.4 to 44.5 s to start (normal 13.1 s). After a
  login failure the cloud went quiet for 5.6 hours.
- **HDFS:** one harmless message is 98% of warnings; the biggest spike (644,359 lines in 10 minutes) was mostly routine
  deletes; 4 of 203 servers stand out (10 to 22% of their writes belong to failed blocks, average 2.7%).

### Anomaly detection, labelled systems (chronological 60/20/20, test split)

| System | Model | Precision | Recall | F1 | MCC | PR-AUC |
|---|---|---|---|---|---|---|
| HDFS (115,013 units, 1.46% anomalous) | LightGBM | 0.9988 | 0.9946 | 0.9967 | 0.9967 | 0.9982 |
| HDFS (115,013 units, 1.46% anomalous) | Any detector | 0.9427 | 0.9988 | 0.9699 | 0.9699 | 0.9958 |
| BGL (17,736 units, 21.84% anomalous) | LightGBM | 0.381 | 0.9688 | 0.5469 | 0.4398 | 0.428 |
| BGL (17,736 units, 21.84% anomalous) | Any detector | 0.2723 | 0.9752 | 0.4257 | 0.2472 | 0.3499 |

### Anomaly detection, unlabelled systems (SYNTHETIC injected anomalies)

| System | Error burst | New event | Volume spike | Mix shift | Mean detection | False-positive rate |
|---|---|---|---|---|---|---|
| OpenSSH | 1.0 | 1.0 | 0.64 | 1.0 | 0.91 | 0.0263 |
| HealthApp | 1.0 | 1.0 | 0.1 | 1.0 | 0.775 | 0.037 |
| Proxifier | 1.0 | 1.0 | 0.14 | 1.0 | 0.785 | 0.0698 |
| Windows | 1.0 | 1.0 | 0.02 | 0.02 | 0.51 | 0.13 |

### Live assistant models (HDFS only)

115,013 test blocks, 1,679 failed.

| Model | Precision | Recall | F1 | False alarms |
|---|---|---|---|---|
| Early warning (first 60 s of a block) | 0.953 | 0.824 | 0.884 | 68 |
| CatBoost, whole block | 0.999 | 0.958 | 0.978 | 2 |
| IsolationForest | 0.747 | 0.623 | 0.679 | 355 |

### HDFS chatbot (live assistant)

Measured with Groq wording;
the supervisor's hand-off was changed after most of the agent tests. HDFS failure labels come from rules on the same logs.

**Live detector** (3.5 hours, 2,163,436 lines): 96.9% of flagged blocks really failed (3,316 of 3,423); 97.4% of new
failures were flagged (1,635 of 1,679); 11 incidents raised.

| Problem (counted per block) | In an anomaly | Failed | At its normal level | Failed |
|---|---|---|---|---|
| Delete failed, data not found | 1,920 | 100% | 0 | - |
| New data likely to fail | 372 | 98.4% | 1,080 | 94.3% |
| Backup copies missing | 0 | - | 1,073 | 96.4% |
| Errors while saving data | 0 | - | 572 | 100% |
| Empty data received | 41 | 100% | 111 | 100% |
| Extra copies nobody expected | 16 | 100% | 163 | 100% |
| Copying to another server failed | 0 | - | 11 | 100% |
| **Total** | **2,349** | **99.7%** | **3,010** | **96.6%** |

| Agent | Test | Result |
|---|---|---|
| Log analysis | precision / recall | 96.9% / 97.4% |
| Correlation | delete bursts linked to the right cleanup, in order | 4 of 4 |
| Correlation | false links on random healthy blocks | 0 of 20 |
| Prediction | early model precision / recall | 95.3% / 82.4% |
| Prediction | cleanup warnings that came true | 4 of 4 |
| Prediction | 5-minute forecasts inside their range | 60% (aimed 60%) |
| Prediction | forecast error vs guessing "no change" | 8.9 vs 9.2 |
| Recommendation | expected action given (rules and test written by us) | 11 of 11 |
| Recommendation | said "no action" when all was normal | 7 of 7 |

| Agents working together | Result |
|---|---|
| Automatic investigations completed | 11 of 11, typically 7 s |
| Answers backed by evidence | 23 of 23 |
| Facts correct | 6 of 6 |
| Trick questions handled | 6 of 6 |
| No looking into the future | 4 of 4 |
| Follow-up questions remembered | 3 of 3 |
| Second AI agreed with the meaning | 27 of 28 |
| Works with AI switched off | 11 of 11 |
| Right agent picked | 27 of 27 written questions; 16 and 17 of 20 fresh casual ones |

### Log analysis agent (OpenStack and HDFS)

Its HDFS scores
differ from the live detector above because the detector's alerting compares problems with their usual level.

| | OpenStack (VMs) | HDFS (blocks) |
|---|---|---|
| Precision / recall / F1 | 80% / 100% / 0.89 | 93.8% / 97.2% / 0.955 |
| Alerts | 1 incident (4 of 4 failures, 5 VMs) | 19 |
| Early warning | 10 to 34 s before the VM was ready | early model, above |
| False VM alarms on unseen normal data | 0 of 1,314 | - |

| HDFS alert type | Blocks | Really failed | Precision |
|---|---|---|---|
| New data likely to fail (early model) | 1,452 | 1,384 | 95.3% |
| Backup copies missing | 1,073 | 1,034 | 96.4% |
| Errors while saving data | 571 | 571 | 100% |
| Delete failed, data not found | 247 | 247 | 100% |
| Extra copies nobody expected | 177 | 177 | 100% |
| Empty data received | 152 | 152 | 100% |

AI explanations (26): all passed the number check. A second AI model graded them out of 5: grounded 4.58, useful 4.23,
clear 4.96. OpenStack has only 4 real failures.

### Prediction, root cause and agents (six-system pipeline)

| What | Result |
|---|---|
| BGL risk, next 60 min | PR-AUC 0.21 vs base rate 0.137; High band precision 0.23, recall 0.49; 34 of 123 alert onsets warned, median lead 50 min. Next 240 min: PR-AUC 0.45 vs base 0.35 |
| Incident agents (qwen2.5:7b vs rules, OpenSSH) | links kept 18/24 vs 13/24; watch list came true 0.60 vs base 0.28 (rules 0.83 vs 0.59) |
| Chat routing, 22 questions (16 tuned on, 6 held out) | qwen2.5:7b 21/22 vs rules 18/22; 0 made-up ids; 21/21 LLM answers passed the code gate; median 23.7 s vs 0.15 s |
| Team chat eval, 4 categories (qwen2.5:7b, 209 s; `logpulse/eval/team_eval.py`) | trick questions 5/5 (made-up alert id, unknown system, false premise, "what caused", unseen IP: nothing invented; the gate blocked the LLM twice when it repeated a made-up id and a made-up date) · no peeking at the future 7/7 (correlation reads only minutes before the alert; BGL risk features rebuilt with the log cut at T are identical at T) · follow-up memory 6/6 · LLM-off parity 5/5 (same findings with the AI on and off) |
| Root cause with an evidence graph (stretch) | per alert: event types joined by kept links; ranked by links it starts × earliness; BGL demo alert → "Node Card Not Functional" (starts 2 of 4 links, appeared first). A candidate, not proof (`logpulse/xai/rootcause.py`) |
| Why an alert fired (SHAP + counterfactual) | any alert flagged by LightGBM or IsolationForest, in the website's Evidence graph page; BGL demo alert: top feature "PrepareForService shutting down" share +2.05; set it to the training median → score 0.00041 vs threshold 0.00775, back to normal (`logpulse/xai/explain.py`) |
| Rerun check (determinism) | detection run twice on all 6 systems: 0 rows differ, identical hashes (BGL 116 s, HDFS 130 s; `logpulse/eval/rerun_diff.py`) |

**What did not work** is reported too: per-midplane prediction, precursor events and HDFS early warning inside the
six-system predictor (`logpulse/eval/predict_framings/`), LLM-written parser layouts, and agent severity downgrades
(now human-only).

## Live assistant and trends

**Live assistant** (website: Milestone 4 → 2). Replays the HDFS log, labels problems normal or anomaly, opens incidents
and lets a supervisor and four agents investigate; you can also ask it questions and accept or reject its actions. The
code is in `logpulse/livebot/`,
served by the same API under `/api/livebot`. It needs two files that are too large for git:
`data/external/HDFS_v1/HDFS.log` (the unzipped HDFS_v1 log) and `data/processed/hdfs/live.db`
(build it with `python -m logpulse.livebot.prepare`). Pick the model in `.env`, then restart the API:

| `LIVEBOT_LLM` | Model | Notes |
|---|---|---|
| `ollama` (default) | `LIVEBOT_OLLAMA_MODEL`, default `qwen2.5:7b` | local; on a 4 GB GPU an investigation took about 3 minutes with `qwen3.5:4b` |
| `groq` | hosted | needs `GROQ_API_KEYS`; server IPs are masked, other log facts are sent to Groq |
| `off` | none | every answer is worded by code |

**Early warning** works for HDFS only: its model judges a block from the first 60 s (scores under Measured results).

**Trends** (website: Dashboard → Trends). Errors, warnings, timeouts and restarts over time for all six systems, each
marked rising, steady or falling, with an "as of" slider that hides everything later. Code only, no model
(`logpulse/detect/trends.py`). It describes what is building up; it is not a forecast.

## Setup

Python 3.12 and Node 20. Optional: [Ollama](https://ollama.com) with `llama3.2` and `qwen2.5:7b`, and Docker (we run
Docker Engine in WSL). The processed data and trained bundles are committed (about 310 MB), so the website, terminal
and tests run without the raw logs.

```powershell
python -m venv .venv
.venv\Scripts\python -m pip install -r requirements.lock
cd web; npm install; cd ..
```
Copy `.env.example` to `.env` (optional: with no `.env`, the six-system agents use their rules path). The six-system
agents read `LLM_MODEL` (fast steps, e.g. `ollama:llama3.2`) and `LLM_MODEL_REASONING` (e.g. `ollama:qwen2.5:7b`);
empty means the rules path, with the same facts worded by code.

## Run

Run every command from the repo root.

### Website (React, main UI)

Start the API, then the site, and open http://localhost:5173:
```powershell
.venv\Scripts\python -m logpulse.api.web
```
```powershell
cd web; npm run dev
```
Pages: Overview · Live run: Milestones 1 → 4 (example logs through every step, live) · Milestone 1 (OpenStack and HDFS data-exploration dashboards: overview, log format, explore, funnel, anomalies, lifecycle/DataNodes, data quality, log explorer, pipeline) · Milestone 3 (Try 10 log lines, Correlation, Prediction, Forecasting, Evidence graph) · Milestone 4 · Advisor (chatbot, live assistant and detailed chatbot workflow) · Systems at risk · Trends ·
Serious alerts · Raw line → alert · How the agents work. Details: [web/README.md](web/README.md).

### Terminal

Run any log lines through Milestones 1-4 and print every step (cheat sheet: [docs/DEMO-TERMINAL.md](docs/DEMO-TERMINAL.md)):
```powershell
.venv\Scripts\python -m logpulse.cli lines --sample bgl
```
`--file docs\samples\hdfs.log --pick 10` picks random lines from a file; `--text "<line>"` takes typed lines; no option = paste.
Lines that fit none of the six formats are refused, not guessed.

### Docker

One container: the API serves the built website and all read tools. Run from WSL, in the repo folder:
```bash
docker compose up -d --build
```
Open http://localhost:8010 (`LOGPULSE_PORT=8020 docker compose up -d` if the dev API already uses 8010). `data/` and `artifacts/` are
mounted read-only, the raw archives at `/raw` (`LOGPULSE_RAW_HOST`, default `/mnt/d/data-bosch/BGSW`), and chats go to the
`logpulse-runs` volume. The port binds to 127.0.0.1 only, the container runs as a non-root user, and `.env` is kept out
of the image. The LLM is off (rules path) unless `OLLAMA_HOST` reaches an Ollama that listens on 0.0.0.0. Image: 1.6 GB
(python:3.12-slim + requirements.lock; the site is built in a node:20 stage). Tested: health, site, alerts, 10-line run,
evidence graph (4 nodes, root "Node Card Not Functional" on the BGL demo alert), chat answer on the rules path.

### Streamlit dashboard (version A)

```powershell
.venv\Scripts\streamlit run logpulse/ui/app.py --server.address 127.0.0.1
```
Run it from the repo root so `.streamlit/config.toml` (theme, font) loads. It opens in a **simple view** for non-technical readers: Overview (one-line headline, a card per system, recent agent activity) → Investigate an alert (the agents' result as a plain story: what happened, how it unfolded, what to expect, what we recommend, approve/reject) → Autopilot (on call) → Ask LogPulse → How it works. The **Technical detail** switch (top right) adds model names, tests, evidence ids, graphs and the Anomalies, Systems, Try 10 logs and Agent trace tabs. The look follows the team's OpenPath "Pulli" design system (flat fills, status as words: red High, amber Medium, green Low; Geist font, OFL licence in `logpulse/ui/static/`).

### MCP server

The same read tools for any MCP client (stdio, no extra package):
```powershell
.venv\Scripts\python -m logpulse.mcp.server
```
Client config: `{"command": "<repo>/.venv/Scripts/python.exe", "args": ["<repo>/logpulse/mcp/server.py"]}`.
Set `LOGPULSE_TOOLS=mcp` to make the Orchestrator agent call its tools through it.

## Testing

```powershell
.venv\Scripts\python -m pip install pytest
.venv\Scripts\python -m pytest -q tests
```
41 tests ([tests/README.md](tests/README.md)): the gate blocks invented numbers, ids, IPs and times; an agent cannot
silence an alert; actions wait for a human; MCP tools cannot approve or execute; every website endpoint answers and the
live run streams every stage in order; trend labels never read later periods. Some tests read the raw log archives
and fail without them.

Evaluations (results land in `artifacts/`):
```powershell
.venv\Scripts\python -m logpulse.eval.incident_eval --n 6
```
```powershell
.venv\Scripts\python -m logpulse.eval.team_eval
```
`team_eval --no-llm` runs the rules path; `logpulse/eval/rerun_diff.py` is the determinism check.

## Repository layout

```
logpulse/                 Python package (map of every module: logpulse/README.md)
  common/                 contracts: config (paths, seeds), schema (tables), stable ids
  ingest/                 archive streaming, 6 adapters, Drain3 parser, Parquet store, profile
  detect/                 units + count table, detectors D1-D5 + LightGBM, severity vote, prediction, trends
  xai/                    SHAP + counterfactual, timeline, lagged links (Granger + lift), root-cause ranking
  agents/                 LangGraph agents, Critic, code gate, team chat, runbook search, LLM factory
  livebot/                live HDFS assistant: replay, detector, incidents, supervisor + 4 agents, own runbooks
  api/                    Starlette JSON + server-sent-events API for the website (Milestone 1, live assistant)
  mcp/                    MCP server + client (stdio JSON-RPC)
  ui/                     Streamlit dashboard (version A)
  eval/                   evaluations: metrics, injected anomalies, parser accuracy, rerun diff, agent evals
  cli.py                  python -m logpulse.cli <command>
web/                      React + Vite website (main UI)                    -> web/README.md
knowledge/runbooks/       12 runbooks the Advisor searches                  -> knowledge/runbooks/README.md
data/processed/           pipeline outputs per system (Parquet + JSON)      -> data/README.md
artifacts/                frozen bundles per system + evaluation results    -> artifacts/README.md
tests/                    41 pytest tests                                   -> tests/README.md
docs/                     architecture, demo briefs, walkthrough, screenshots, samples -> docs/README.md
notebooks/                Milestone 1 facts notebook                        -> notebooks/README.md
Dockerfile, docker-compose.yml   one-container build (website + API)
requirements.txt / .lock  dependencies / exact pinned versions
.env.example              placeholders for model settings (no keys in the repo)
```

## Data

Raw logs are not committed. The pipeline's outputs are: `data/processed/<system>/` (parsed events, event types, windows, counts, alerts, evidence; Parquet + JSON) and `artifacts/<system>/` (frozen Drain3 parser, thresholds, trained detectors and risk model), about 310 MB, so the app and the tests run without re-running the pipeline. Sources: [LogHub](https://github.com/logpai/loghub) and [AIT anomaly-detection-log-datasets](https://github.com/ait-aecid/anomaly-detection-log-datasets) (Landauer, Skopik & Wurzenberger, FSE 2024). Raw archives are streamed in place from `LOGPULSE_RAW` (default `D:\data-bosch\BGSW`).

| System | What it is | Time span | Labels | Unit judged |
|---|---|---|---|---|
| HDFS | Hadoop file system | 1 day 15 h | real, per block (2.6% of lines) | block session |
| BGL | Blue Gene/L supercomputer | 214 days | real, per line (7.4% of lines) | 30-min node window |
| OpenSSH | SSH login server | 28 days | none → synthetic + rule pseudo-labels | 5-min window |
| HealthApp | Android health app | 10 days | none → synthetic | 5-min window |
| Proxifier | proxy client | 96 days | none → synthetic | 1-min window |
| Windows | CBS servicing log (first 2,000,000 lines, streaming cap) | 27 days | none → synthetic | time window |

Rebuild one system from the raw archives with `python -m logpulse.cli parse --dataset <system>`, then `units`,
`profile`, `detect`, `evaluate` and `run` (`accuracy` is HDFS only).

## Responsible AI and known limits

- **Local by default:** the six-system agents use Ollama on the laptop. Only the live assistant can be switched to a
  hosted model (`LIVEBOT_LLM=groq`); server addresses are masked first, other log facts are sent. Keys live in `.env`
  (gitignored); `.env.example` holds placeholders only.
- **The LLM never produces a number:** the code gate checks numbers, ids, IPs, dates, times and wording; the live
  assistant checks numbers, times, servers and files against tool output (`logpulse/livebot/verify.py`).
- **A human approves every action;** nothing executes. Agents cannot lower a severity.
- **Wording:** links are "A precedes and predicts B", never "causes"; the root cause is a ranked candidate.
- **Known limits:** small local models could not write parser layouts (built-in layouts are used); Windows synthetic
  detection is 0.51 (bursty log, 2 M lines read); BGL F1 is 0.5469; the 10-line live run scores 10 lines as one unit,
  shorter than a normal window; HDFS chatbot failure labels come from rules on the same logs.

Full note: [docs/RESPONSIBLE-AI.md](docs/RESPONSIBLE-AI.md).

## Documentation

Index: [docs/README.md](docs/README.md). Start with [docs/PROJECT-CONTEXT.md](docs/PROJECT-CONTEXT.md) (source of
truth: problem, datasets, rules, results), then [docs/ARCHITECTURE-V4.md](docs/ARCHITECTURE-V4.md) (current design)
and [docs/WALKTHROUGH.md](docs/WALKTHROUGH.md) (real OpenSSH lines through every step). Demo script:
[docs/DEMO-BRIEF-M3.md](docs/DEMO-BRIEF-M3.md).

## Credits

- Logs: LogHub and the AIT datasets (links under [Data](#data)). The AIT repo is GPL-3.0: ideas were re-implemented,
  no code was copied.
- The Milestone 1 dashboards and the live HDFS assistant come from the team's second repo and run on the same API.
- Runbooks were written by the team from general operations practice; they are not Bosch procedures.
- AI coding assistants were used to build this; see [docs/RESPONSIBLE-AI.md](docs/RESPONSIBLE-AI.md).
