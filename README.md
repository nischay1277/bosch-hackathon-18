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

### Live assistant models (HDFS only, measured in the one-dataset build)

115,013 test blocks, 1,679 failed.

| Model | Precision | Recall | F1 | False alarms |
|---|---|---|---|---|
| Early warning (first 60 s of a block) | 0.953 | 0.824 | 0.884 | 68 |
| CatBoost, whole block | 0.999 | 0.958 | 0.978 | 2 |
| IsolationForest | 0.747 | 0.623 | 0.679 | 355 |

### HDFS chatbot (live assistant)

Measured in the one-dataset build ([pavithra2870/LogPulse](https://github.com/pavithra2870/LogPulse)) with Groq wording;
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

### Log analysis agent (OpenStack and HDFS, from the team's earlier build)

This agent is in [pavithra2870/LogPulse](https://github.com/pavithra2870/LogPulse), not in this repo. Its HDFS scores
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

**Early warning** works for HDFS only: its model judges a block from the first 60 s (scores under Measured results).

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
