# PROJECT CONTEXT: LogPulse – Predictive Incident Intelligence
Bosch BGSW AI Hackathon, VIT Chennai (Mon 7 – Tue 8 Dec 2026). Problem slides: `D:\bosch\*.jpeg` (4 photos).
**What this file is:** the single source of truth for the project. Hand it to any LLM to continue the work or **generate the presentation** (§11).
**Rule for any LLM reading this:** use only facts written here. Numbers come **only** from §8. If a value isn't there, write "TBD". Never invent results, users or metrics.
**Update §0, §8, §9** at 12:00 and 16:30 Mon, and 14:30 Tue (and whenever a feature changes status).

---

## 0. Live status
| Field | Value |
|---|---|
| Problem statement | LogPulse – Predictive Incident Intelligence (§2) |
| Target data | **TBD – Bosch "provided log dataset (application + infrastructure)"; path not yet received** |
| Team + lanes | TBD (§7) |
| Works end-to-end (verified live) | nothing yet |
| Works but simulated / mocked (say so in the demo) | none yet |
| Not started / cut | Day 2 items (correlation, prediction, advisor) – not started by design |
| Repo | https://github.com/nischay1277/bosch-hackathon-18 (local: `D:\bosch\logpulse`, branch `main`) |

## 1. One-line pitch
LogPulse turns raw application + infrastructure logs into evidence-backed early warnings: every anomaly it raises links back to the exact log lines and metric windows that triggered it.

## 2. Problem statement and judging criteria (transcribed from the slides)
**Problem statement:**
> Build an AI agent or a system of collaborating agents that analyses historical application and infrastructure log data to identify abnormal behaviour, detect emerging issues and predict potential system failures before they occur.

**Explanation (slide):** applications generate massive logs (events, errors, performance signals); engineers usually investigate only after an issue; hard to find patterns and relationships across services. Build an AI system that understands log patterns, detects anomalies, correlates events, predicts failures and recommends preventive actions.
**Solution flow (slide):** 1 Understand logs → 2 Detect anomalies → 3 Correlate events → 4 Predict failures → 5 Recommend actions.

**Day 1 – "Build the System's Eyes"** (explore logs, understand behaviour, detect early signals)
1. Ingest & explore: load the provided dataset (application + infrastructure); explore formats/schema (JSON, text, structured); understand sources, services, time range.
2. Parse & structure: clean/normalise (remove noise, unify fields); extract timestamp, service, level, error code, message, resource; convert to a queryable format (CSV / Parquet / index).
3. Key events & metrics: identify important events (errors, warnings, restarts, slow requests, timeouts); baseline metrics (log volume, error rate, response time, CPU/memory if available); visualise trends and patterns.
4. Detect early anomalies: basic detection (threshold / statistical / ML-based); unusual error spikes, response-time increase, resource-usage anomalies; highlight early-warning signals **with evidence (log snippets, metrics, time window)**.
5. Summarise & share insights: key findings; top anomalies and affected services/components; insights to feed Day 2.
- **Milestone 1 (Setup & Exploration):** dataset loaded and explored; log format and structure understood; key services, events, metrics identified.
- **Milestone 2 (Anomaly Detection):** **build the Log Analysis Agent**; detect unusual patterns and error spikes; identify early-warning signals with evidence.
- **Day 1 checkpoint question:** *"Show us how you explored the logs, what key patterns you found, and what early signals indicate risk."*
- **Expected outcome:** logs ingested → structured log data → key metrics & trends → early anomalies → findings & evidence.

**Day 2 – "Build the System's Brain & Advisor"** (later)
1. Correlate & enrich: correlate related events across services and time; enrich with context (service, environment, version, dependency); build an event timeline.
2. Predict incidents: ML/AI models to predict incidents; risk patterns (error spike, resource saturation, rising latency); score and prioritise (High/Medium/Low).
3. Actionable recommendations: remediation for predicted/ongoing issues; next best actions (restart service, scale up, clear queue); confidence and impact (e.g. expected recovery time).
4. Advisor Agent (LLM/rules/tools): natural-language queries ("Why is CPU high?", "What should I do?"); explain root cause with evidence from logs, metrics, predictions.
5. End-to-end demo: unified workflow; correlation, prediction, recommended actions; simple dashboard (events, risk, actions).
- **Milestone 3:** build Correlation and Prediction agents; predict incidents/failures; actionable, explainable recommendations.
- **Day 2 checkpoint:** *"Show the end-to-end working solution that correlates, predicts and recommends with clear evidence."*

**Expected deliverables:** working prototype (Web or Docker); **multi-agent implementation (at least 3–5 agents)**; dashboard/UI with insights (events, predictions, risks); prediction result with explanation (why & what next); short presentation (≤ 5 min).
**Stretch (optional):** RCA with evidence graph; trend forecasting (time to failure); NL query ("what's with your logs?"); interactive dashboard with service health & risk; LLM/agentic frameworks (LangGraph / CrewAI).
**Judging criteria / times:** not on the slides → **TBD, ask the mentors.** Assumed from earlier BGSW events (`D:\resume-review\prep\bosch-hackathon-playbook.md`): live end-to-end ~40%, robustness on unseen data ~20–30%, responsible AI ~15%, grounded AI quality ~10–15%, innovation ~10%, honesty is scored. Previous events had a Day-1 evening shortlist cut.

## 3. Requirements → how we meet them (Day 1)
| # | Requirement | How we meet it | Owner | Status |
|---|---|---|---|---|
| R1 | Ingest + explore app & infra logs | Ingest step: format sniffing (JSON / key=value / regex text / CSV), dataset profile (lines, sources, services, time range, levels) | TBD | Not started |
| R2 | Parse & structure | Drain3 template mining + field extraction → one `events` table in Parquet, queried with DuckDB | TBD | Not started |
| R3 | Key events & baseline metrics | Per service × time window: volume, error rate, warn rate, top templates, latency/CPU/mem if present | TBD | Not started |
| R4 | Detect early anomalies (threshold / statistical / ML) | 3 detectors, each explainable: (a) robust z-score spike on rates, (b) novel/rare template, (c) IsolationForest on window template-count vectors | TBD | Not started |
| R5 | Evidence for every signal | Every anomaly gets an ID and evidence IDs → raw log line ranges + metric window vs baseline, resolvable in the UI | TBD | Not started |
| R6 | Log Analysis Agent (Milestone 2) | LangGraph agent over these tools; LLM writes the summary only from computed facts; validator rejects unknown numbers/IDs; rules fallback | TBD | Not started |
| R7 | Summarise insights for Day 2 | `findings.json` (top anomalies, affected services, early signals) + dashboard panel | TBD | Not started |

## 4. Architecture
Solid arrows = Day 1. Dotted arrows = Day 2 (later).
```mermaid
flowchart TD
  RAW["Raw logs - app and infra"] --> ING["Ingest and Parse Agent - format sniff, Drain3 templates"]
  ING --> DB[("SQLite - events, windows, templates")]
  DB --> MET["Metrics - volume, error rate, latency per service per window"]
  MET --> ANA["Log Analysis Agent - spike, novelty, IsolationForest, vote, evidence IDs"]
  ANA --> SUM["Insight summary - LLM sees computed facts only"]
  SUM --> VAL{"Validator - do all numbers and IDs exist in the facts?"}
  VAL -->|pass| UI["Dashboard"]
  VAL -->|fail| RULES["Rules summary - no LLM"]
  RULES --> UI
  DB -.-> COR["Day 2 - Correlation Agent - cross-service timeline"]
  ANA -.-> COR
  COR -.-> PRE["Day 2 - Prediction Agent - risk H M L, time to failure"]
  PRE -.-> ADV["Day 2 - Advisor Agent - NL questions, actions need human approval"]
  ADV -.-> VAL
```

**Plain-text version (shows in any viewer):**
```text
DAY 1 - EYES
  Raw logs (app + infra)
     |
     v
  [Agent 1] Ingest & Parse ......... detect format, Drain3 templates, extract fields
     |
     v
  [SQLite] events / windows / templates
     |
     v
  Metrics .......................... volume, error rate, latency per service per window
     |
     v
  [Agent 2] Log Analysis ........... 3 detectors (spike, novelty, IsolationForest) -> vote -> evidence IDs
     |
     v
  Insight summary (LLM, facts only)
     |
     v
  Validator: every number + ID must exist in the facts
     |-- pass --> Dashboard
     '-- fail --> Rules summary (no LLM) --> Dashboard

DAY 2 - BRAIN & ADVISOR (later)
  SQLite + anomalies --> [Agent 3] Correlation (cross-service timeline)
                     --> [Agent 4] Prediction (risk H/M/L, time to failure)
                     --> [Agent 5] Advisor (NL Q&A, actions need human approval) --> Validator
```

**Components (Day 1):**
| Component | Responsibility | Tech | Why this choice |
|---|---|---|---|
| Ingest & Parse | Load files, detect format, extract fields, mine templates | Python, Drain3, pandas | Drain3 is the standard online log-template miner; templates make logs countable and explainable |
| Store | Structured events + window aggregates | **SQLite (default)**; DuckDB + Parquet only if the dataset is too big | SQLite: stdlib, team knows it, same file as the LangGraph checkpointer. DuckDB is columnar and faster for big GROUP BY time-window queries. Decide on dataset size |
| Metrics | Baselines per service/window | DuckDB SQL / pandas | Deterministic numbers the LLM is never allowed to invent |
| Detectors | Spike (median/MAD z-score), novelty (first-seen/rare template at WARN+), pattern (IsolationForest) | numpy, scikit-learn | Covers the slide's "threshold / statistical / ML"; each fires with a stated reason |
| Log Analysis Agent | Orchestrates tools, ranks anomalies, writes findings | LangGraph (proposed, TBD) | Stretch goal names it; checkpointer + interrupt reused on Day 2 |
| Validator | Rejects any number/ID in LLM output not present in the facts JSON; falls back to rules text | Python | Grounding enforced in code, not in the prompt |
| UI | Overview, timeline, anomaly table, evidence drawer, findings | **TBD** (Streamlit + Plotly proposed) | Fastest Python dashboard |

**Data contract (draft):**
- `events` row: `event_id, ts, source (app|infra), service, host, level, template_id, template, params, error_code, latency_ms?, cpu?, mem?, raw, file, line_no`
- `anomaly`: `anomaly_id, service, window_start, window_end, detectors[], score, severity (H/M/L), reason, evidence_ids[]`
- `evidence`: `evidence_id, kind (log_lines|metric_window|template), ref (file+line range or SQL), summary`
- `findings.json`: `{dataset_profile, top_anomalies[], early_signals[], affected_services[], generated_by (llm|rules)}`

## 5. Design decisions, including what we borrowed
| Decision | Borrowed or our own | Why it's the better choice here |
|---|---|---|
| Evidence IDs on every claim, re-fetchable live in the UI | Borrowed (incident-zero / earlier BGSW teams; own `oncall-agent` schemas.py) | Mentors resolved evidence IDs live at earlier events; directly answers "early signals with evidence" |
| "Model proposes, code decides": LLM never computes numbers; validator checks every number/ID | Own (TenantGuard gateway, oncall-agent `policy.py` claim checks) | Stops hallucinated metrics in the summary |
| Rules fallback that works with no LLM | Borrowed (earlier teams lost runs to free-tier quotas) | Demo survives quota/Wi-Fi loss |
| Three independent detectors with a vote instead of one model | Own | Each signal has a human-readable reason; agreement raises confidence |
| Confidence capped by evidence (`min(model, evidence)`) | Borrowed (earlier BGSW teams) | Avoids "confidently wrong" outputs seen at the on-call event |
| Honest evaluation ledger (precision/recall vs dataset labels, or vs injected faults, labelled as such) | Borrowed (earlier teams) + own (Incident Atlas eval) | Honesty is scored; gives real numbers for §8 |
| Bind UI to 127.0.0.1 | Borrowed (a team found their dashboard open on venue Wi-Fi) | Safety, zero cost |
| Day 2 Advisor: BM25 retrieval over runbooks, withhold answer on weak evidence | Own (Incident Atlas) | Already built and evaluated pattern |
| Day 2 actions behind LangGraph `interrupt` human approval | Own (`D:\bosch-prep\oncall-agent`) | Recommends restarts/scale-ups without executing them unapproved |

## 6. Responsible AI & security
- **Where AI is used / not used:** LLM only writes summaries/explanations (Day 1) and answers questions (Day 2). Parsing, metrics, detection and scoring are deterministic code.
- **How hallucinations are controlled:** LLM sees only a facts JSON; output schema requires evidence IDs; validator rejects unknown numbers/IDs and falls back to the rules summary.
- **Which actions need human approval:** Day 2 recommended actions (restart, scale, clear queue) are proposals only; nothing executes without approval.
- **Safety controls:** read-only on the dataset; UI on 127.0.0.1; every LLM call has a timeout + fallback.
- **Secrets and data handling:** API keys in `.env` (gitignored); logs may contain IPs/user IDs → mask in UI/LLM prompts (TBD).
- **Known limitations:** TBD after first run.

## 7. Team plan
| Lane | Owner | AI tool (declared on team form) | Folder |
|---|---|---|---|
| L1 Ingest & parse | TBD | TBD | `logpulse/ingest/` |
| L2 Metrics & detectors | TBD | TBD | `logpulse/detect/` |
| L3 Agent + LLM + validator | Nischay (proposed) | Claude Code | `logpulse/agents/` |
| L4 Dashboard | TBD | TBD | `logpulse/ui/` |
| L5 Evaluation, docs, pitch | TBD | TBD | `docs/`, this file |

**Timeline (Mon; mentor times TBD – confirm):**
| By | Checkpoint |
|---|---|
| 12:45 | Stack chosen, repo + venv up, dataset located |
| 13:45 | **Risk spike done:** provided dataset parsed by Drain3 → Parquet; profile numbers (Milestone 1) |
| 15:30 | Metrics + spike/novelty detectors + evidence IDs working end to end (ugly UI ok) |
| 16:30 | Dashboard demo path works; LLM summary + validator; eval numbers into §8; update this file |
| ~17:00 | Milestone submission (assumed from earlier event) → 2-min pitch ready |

**Must (Day 1 demo path):** ingest+parse provided data; per-service window metrics; spike + novelty detectors; evidence IDs; dashboard (overview, timeline, anomaly table, evidence drawer); rules-based findings.
**Should:** IsolationForest detector; LLM summary with validator; precision/recall vs labels; masking of IPs/IDs.
**Cut today:** correlation, prediction, advisor chat, Docker, auth, live streaming ingestion.

**Riskiest piece:** the provided dataset's shape (formats, whether it has service names, metrics, incident labels). Spike: parse it in ≤1 h. Fallback: LogHub samples (§12) + synthetic incidents.

## 8. Measured results (ONLY real numbers)
| Metric | Value | How measured |
|---|---|---|
| | | |

## 9. Decisions log (append: time, decision, why)
- 12:35 Mon – Agents: decide only after Bosch's dataset + instructions arrive. Store: SQLite is acceptable (familiar, stdlib, also the LangGraph checkpointer); DuckDB only if the dataset is large enough that SQLite aggregations get slow. Decide when we see the dataset size. CrewAI not planned (LangGraph gives explicit flow, interrupts, checkpointing).
- 12:25 Mon – Repo = nischay1277/bosch-hackathon-18 (created by Nischay). Open choices awaiting Nischay: dataset path, UI stack, LLM provider, which agents to build (defaults proposed: Streamlit + Plotly; hosted LLM + Ollama + rules fallback; 2 agents on Day 1).
- 12:15 Mon – Problem = LogPulse. Day 1 scope = Eyes only. Grounded-by-evidence design borrowed from earlier BGSW on-call teams and own oncall-agent / Incident Atlas / TenantGuard.

## 10. Demo script (≤90 s, Day 1 checkpoint)
1. Dataset overview: lines, sources, services, time range, parse rate, number of templates.
2. Timeline: volume and error rate per service; anomaly markers.
3. Click the top anomaly → which detectors fired, score, reason; evidence drawer shows the raw log lines and the metric window vs baseline.
4. Early signals panel: novel/rare warnings that appeared before the error burst (lead time in minutes, if timestamps allow).
5. Findings: 3–5 bullet insights, each with evidence IDs; click an ID → raw lines. Toggle "no LLM" → same facts from rules.
6. (If labels exist) precision / recall vs the dataset's labels from §8.

## 12. Datasets
1. **Primary: Bosch's provided dataset** (slide says "application + infrastructure"). Path TBD.
2. **Fallbacks (verify links before downloading; downloads need Nischay's OK):**
   - **LogHub** (`github.com/logpai/loghub`): 2k-line labelled samples of 16 systems for dev; full sets on Zenodo. **HDFS_v1** (block-level anomaly labels, app logs), **BGL** (per-line alert labels, infrastructure/hardware), **OpenStack**. Good for parsing + detection + precision/recall.
   - **Multi-source distributed-system data** (Nedelkoski/Bogatinovski et al., OpenStack testbed, Zenodo): logs + metrics + traces with injected faults. Good for Day 2 correlation.
   - **RCAEval** benchmark (microservice systems such as Online Boutique / Sock Shop / Train Ticket): metrics + logs + traces with root-cause labels. Good for Day 2 RCA.
   - **Synthetic incidents** we generate (e.g. DB pool exhaustion → latency → 5xx across services) with known fault times; label as synthetic.
3. **Gaps to check in any dataset:** single-system LogHub logs have no service field across services, no CPU/memory/latency metrics and no incident timestamps, so they can't show cross-service correlation or lead time on their own.

---

## 11. Presentation brief (give this whole file to an LLM with the prompt below)
**Prompt to paste:**
> Using ONLY the facts in this file, create a 12-slide presentation for a ≤5-minute hackathon pitch to Bosch engineers. One idea per slide, ≤5 bullets, ≤10 words per bullet, plus 2–3 sentences of speaker notes per slide. Use numbers only from §8; if a value is TBD, show "TBD", don't invent. Turn the Mermaid diagram in §4 into the architecture slide. Tone: engineering, honest, no hype. Mark anything listed as simulated in §0 as "simulated". Output slide-by-slide text (and python-pptx code if asked).

| # | Slide | Source |
|---|---|---|
| 1 | Title: name, one-line pitch, team | §1, §7 |
| 2 | The problem and why it matters to Bosch | §2 |
| 3 | Our answer in one line | §1 |
| 4 | Architecture | §4 |
| 5 | How AI is used, and where it isn't | §6 |
| 6 | Key design decisions | §5 |
| 7 | Safety and evidence | §6 |
| 8 | Live demo path | §10 |
| 9 | Results | §8 only |
| 10 | Responsible AI & security | §6 |
| 11 | Limitations and what's next | §6, §3 |
| 12 | Team, roles, AI tools declared | §7 |
