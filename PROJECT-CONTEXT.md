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
| Target data | **Given by Bosch:** LogHub (`github.com/logpai/loghub`) and AIT anomaly-detection-log-datasets (`github.com/ait-aecid/anomaly-detection-log-datasets`). Which subsets we demo: **TBD (proposal in §12)** |
| Team + lanes | TBD (§7) |
| Works end-to-end (verified live) | nothing yet |
| Works but simulated / mocked (say so in the demo) | none yet |
| Not started / cut | Day 2 items (correlation, prediction, advisor) – not started by design |
| Repo | https://github.com/nischay1277/bosch-hackathon-18 (local: `D:\bosch\logpulse`, branch `main`) |
| Open decisions | LLM provider (hosted key? which), UI stack (Streamlit proposed), dataset downloads (BGL + OpenStack + 2 repos), DeepLog comparison on Day 2 (yes/no) |

## 1. One-line pitch
LogPulse turns raw application + infrastructure logs into evidence-backed early warnings: every anomaly it raises links back to the exact log lines, templates and time windows that triggered it, and its accuracy is measured against the datasets' own labels.

## 2. Problem statement and judging criteria (transcribed from the slides)
**Problem statement:**
> Build an AI agent or a system of collaborating agents that analyses historical application and infrastructure log data to identify abnormal behaviour, detect emerging issues and predict potential system failures before they occur.

**Explanation (slide):** applications generate massive logs (events, errors, performance signals); engineers usually investigate only after an issue; hard to find patterns and relationships across services. Build an AI system that understands log patterns, detects anomalies, correlates events, predicts failures and recommends preventive actions.
**Solution flow (slide):** 1 Understand logs → 2 Detect anomalies → 3 Correlate events → 4 Predict failures → 5 Recommend actions.
**Datasets (given verbally by Bosch, 7 Dec):** LogHub and the AIT anomaly-detection-log-datasets repo (§12).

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
| R1 | Ingest + explore app & infra logs | One **dataset adapter** per dataset (header layout, grouping key, label file). Profile: lines, time span, components/nodes, levels, templates, label ratio | TBD | Not started |
| R2 | Parse & structure (no hand-written per-message rules) | Header: `dateutil` + level vocabulary. Message: **Drain3** learned templates. LLM names each template once (category, variables), checked by code. Stored in SQLite | TBD | Not started |
| R3 | Key events & baseline metrics | Per time window and per session: volume, error/warn rate, template counts, new templates, inter-arrival time, per-category counts (memory/disk/network/hardware…) | TBD | Not started |
| R4 | Detect early anomalies (threshold / statistical / ML) | 5 detectors (§4), vote, severity; evaluated against dataset labels | TBD | Not started |
| R5 | Evidence for every signal | Anomaly → evidence IDs → raw log lines (file + line), template, window vs baseline; resolvable in the UI | TBD | Not started |
| R6 | Log Analysis Agent (Milestone 2) | LangGraph agent with the detectors as tools; LLM writes the summary from computed facts only; validator; rules fallback | TBD | Not started |
| R7 | Summarise insights for Day 2 | `findings.json` + dashboard panel: top anomalies, affected components, early signals, lead time where measurable | TBD | Not started |

## 4. Architecture
Solid arrows = Day 1. Dotted arrows = Day 2 (later).
```mermaid
flowchart TD
  USER["User or dashboard - run dataset X, or ask a question"] --> ORC{"Orchestrator - LangGraph supervisor, state, checkpointer"}
  ORC --> ING["Agent 1 Ingest and Parse - LLM infers log layout and names templates, code validates"]
  ING --> DB[("SQLite - events, templates, windows, sessions, anomalies, evidence")]
  ING -->|parse rate too low| ORC
  ORC --> DET["Detection engine - code only, rules D1 to D5, vote, severity"]
  DB --> DET
  DET --> ANA["Agent 2 Log Analysis - LLM investigates top anomalies with evidence tools"]
  ANA --> VAL{"Validator - every number and ID exists?"}
  VAL -->|pass| REP["Findings report and dashboard"]
  VAL -->|fail, retry once| ANA
  VAL -->|fail again| RULES["Rules summary - no LLM"]
  RULES --> REP
  DET --> EVAL["Evaluator - precision, recall, F1 vs labels"]
  EVAL --> REP
  ORC -.-> COR["Agent 3 Correlation - Day 2"]
  COR -.-> PRE["Agent 4 Prediction - Day 2"]
  PRE -.-> ADV["Agent 5 Advisor - Day 2, NL questions, actions need approval"]
  ADV -.-> VAL
```

**Agents (LLM decides inside a bounded job; code computes every number):**
| Agent | Day | LLM does | Code does | Tools it can call |
|---|---|---|---|---|
| Orchestrator | 1 | Day 1: nothing (fixed graph with conditional edges). Day 2: routes free-text questions to the right agent | Runs the pipeline in order, retries, checkpoints state, human-approval interrupts | all agents |
| 1 Ingest & Parse | 1 | Looks at 20 sample lines of an unknown file and proposes the header layout from a fixed list of field types; names each template (category, variables), batched ~20 templates per call | Tests the layout on 10k lines (parse rate must be ≥ 99%, else feedback and retry, max 3); Drain3 learn/freeze/match; checks names | `sample_lines`, `test_layout`, `run_parser`, `save_template_names` |
| 2 Log Analysis | 1 | For the top-K ranked anomalies, chooses which evidence to pull, decides which ones belong together (same node/time/template), writes findings with evidence IDs; answers the 3 checkpoint questions (how we explored, key patterns, early signals) | Detectors D1–D5, ranking, severity, evaluation, validator | `get_anomalies`, `get_window_stats`, `compare_to_baseline`, `get_raw_lines`, `get_template_history` |
| 3 Correlation | 2 | Proposes links between anomalies (cause → effect) | Checks time order, shared node/component, co-occurrence counts | timeline, topology, co-occurrence |
| 4 Prediction | 2 | Explains the risk score | Model: failure in next window, H/M/L, lead time | features, model |
| 5 Advisor | 2 | Answers NL questions, recommends actions from runbooks | Retrieval (BM25), action allowlist, approval interrupt | all read tools, runbook search |
LLM call budget per run (Day 1): template naming ≈ number of templates / 20 calls; investigation ≈ top-K × 3–6 tool calls (K = 10–20). Small next to the parsing time; every call has a timeout and the rules fallback.

**Plain-text version (shows in any viewer):**
```text
DAY 1 - EYES
  User / dashboard: "analyse dataset X"
     |
  [Orchestrator] LangGraph supervisor (state, checkpointer, retries)
     |
  [Agent 1] Ingest & Parse ........ LLM proposes the header layout from 20 sample lines -> code tests it on 10k lines
     |                              (parse rate >= 99% or retry) -> Drain3 learn / freeze / match
     |                              -> LLM names templates in batches -> code checks the names
  [SQLite] events / templates / sessions / windows / anomalies / evidence
     |
  Detection engine (code only) .... rules D1-D5 -> vote -> severity -> ranked anomalies
     |----> Evaluator ............. precision / recall / F1 vs dataset labels (this is our proof)
     |
  [Agent 2] Log Analysis .......... LLM takes the top-K anomalies, calls evidence tools, groups related ones,
     |                              writes findings with evidence IDs
  Validator -> pass: Findings report + Dashboard | fail: retry once, then rules summary

DAY 2 - BRAIN & ADVISOR (later)
  [Agent 3] Correlation (components, nodes, time) -> [Agent 4] Prediction (failure in next window, H/M/L)
  -> [Agent 5] Advisor (NL Q&A, runbook retrieval, actions need human approval) -> Validator
```

**Two ways to group logs (the adapter decides):**
| Grouping | Datasets | What a "unit" is | Label granularity |
|---|---|---|---|
| By session ID | HDFS (block ID), Hadoop (application ID), OpenStack (instance ID) | one block / job / VM lifecycle | per session |
| By time window | BGL (node + time), Linux, Apache, OpenSSH | one window, e.g. 5 min per node | per line (BGL) → window is anomalous if any line is |

**Parser phases (templates are learned, then frozen):**
1. *Learn* on the training period: Drain3 `add_log_message` builds and generalises templates (cluster IDs never change; only `<*>` positions widen).
2. *Freeze* and save the template state.
3. *Match* on the detection period: Drain3 `match` only. A line that matches no template gets a new template and is flagged as a **new event type** (D1). Known events keep the same ID, so detection is repeatable.
Speed-up: cache `masked message -> template ID`, so each distinct message is parsed once and repeats are a dictionary lookup.

**Detectors in the Log Analysis Agent:**
| # | Detector | Fires when | Works on | Day 1 |
|---|---|---|---|---|
| D1 | New event type | a template never seen in the normal baseline appears | sessions + windows | Must |
| D2 | Count-vector distance | a session's/window's template-count vector is far from every normal one (idf-weighted) | sessions + windows | Must |
| D3 | Rate spike | robust z-score (median/MAD) of error, warn or per-category counts > threshold | time windows | Must |
| D4 | Sequence length / n-gram | unusual length or unseen event pair (2-gram) | sessions | Should |
| D5 | IsolationForest | window/session feature vector is an outlier | sessions + windows | Should |
Thresholds (D2 distance, D3 z-score, D5 contamination) are picked on a validation slice of the training period (e.g. highest F1, or a false-alarm budget per day), then frozen before the test period.
D1, D2 and D4 follow the simple techniques evaluated in the AIT repo (we re-implement them; the repo is GPL-3.0, so we don't copy its code). Votes: ≥2 detectors or an ERROR/FATAL spike → High; 1 detector → Medium/Low by level.

**"Resource usage" without metrics:** these datasets have no CPU/memory/latency columns. The LLM labels each template once with a category (memory, disk, network, hardware, auth, app-error, lifecycle, other), so we can count and spike-detect "memory-related events per window". Labelled in the UI as derived from logs.

**Components (Day 1):**
| Component | Responsibility | Tech | Why this choice |
|---|---|---|---|
| Dataset adapters | Per-dataset header layout, grouping key, label loader | Python | New logs (e.g. a hidden test) need only a new adapter, not new code paths |
| Parser | Header fields + Drain3 templates + template naming | `dateutil`, Drain3, LLM (once per template) | Learns templates instead of hand-written rules; AIT/LogHub ground-truth templates are used only to **measure** our parser |
| Store | Events, templates, sessions, windows, anomalies, evidence | **SQLite (default)**; DuckDB only if a full dataset is too slow | Stdlib, team knows it, same file as the LangGraph checkpointer |
| Detectors | D1–D5 above | numpy, pandas, scikit-learn | Simple, explainable, and directly comparable with the AIT baselines |
| Evaluator | Precision / recall / F1 per detector and for the vote | Python | Real numbers for §8; honest comparison |
| Log Analysis Agent | Runs detector tools, ranks anomalies, writes findings | LangGraph | Stretch goal names it; checkpointer + interrupt reused on Day 2 |
| Validator | Rejects any number/ID in LLM text that is not in the facts JSON | Python | Grounding enforced in code, not in the prompt |
| UI | Overview, timeline, anomaly table, evidence drawer, evaluation panel | **TBD** (Streamlit + Plotly proposed) | Fastest Python dashboard |

**Data contract (draft):**
- `events`: `event_id, dataset, ts, component, node, session_id, level, template_id, params, raw, file, line_no, label`
- `templates`: `template_id, dataset, text, count, first_seen, category, var_names, named_by (llm|rules)`
- `anomaly`: `anomaly_id, dataset, unit (session|window), unit_id, window_start, window_end, detectors[], score, severity (H/M/L), reason, evidence_ids[]`
- `evidence`: `evidence_id, kind (log_lines|template|window_stats), ref (file + line range, or SQL), summary`
- `findings.json`: `{dataset_profile, top_anomalies[], early_signals[], affected_components[], evaluation{}, generated_by (llm|rules)}`

## 5. Design decisions, including what we borrowed
| Decision | Borrowed or our own | Why it's the better choice here |
|---|---|---|
| Use the datasets' labels to measure every detector (precision/recall/F1) | Own | Most teams will only show charts; we show how often we're right |
| Re-implement the AIT repo's simple detectors (new events, count vectors, sequence length, n-grams) as tools | Borrowed idea (Landauer et al., FSE 2024) | Their review found simple techniques are strong on these datasets; explainable; published numbers to compare against |
| Drain3 for templates; LogHub/AIT ground-truth templates only as an answer key | Own | No hand-written rules, works on unseen logs, and parser accuracy becomes measurable |
| LLM names each template once (category, variables), validated by code | Own | "Understands logs" at the cost of a few hundred calls, not millions; enables resource-category signals without metrics |
| Dataset adapters + two grouping modes (session / time window) | Own (mirrors AIT `--time_window` option) | Same pipeline for HDFS-style and BGL-style logs; robust to a hidden test set |
| Evidence IDs on every claim, re-fetchable live in the UI | Borrowed (earlier BGSW teams; own `oncall-agent` schemas.py) | Mentors resolved evidence IDs live at earlier events |
| "Model proposes, code decides": LLM never computes numbers; validator checks every number/ID | Own (TenantGuard, oncall-agent `policy.py`) | Stops hallucinated metrics |
| Rules fallback with no LLM | Borrowed (earlier teams lost runs to free-tier quotas) | Demo survives quota/Wi-Fi loss |
| No deep models (DeepLog, LogBERT) and no per-line LLM classification on Day 1; DeepLog only as an optional Day 2 comparison | Own, backed by Landauer et al. (FSE 2024) and Le & Zhang (ICSE 2022) | Simple detectors are competitive on these datasets, explainable, fast on a laptop; per-line LLM calls on millions of lines are too slow and non-deterministic |
| Chronological split in addition to the AIT random split | Own | A real system only knows the past; shows whether results hold over time |
| Confidence capped by evidence (`min(model, evidence)`) | Borrowed (earlier BGSW teams) | Avoids confidently wrong outputs |
| Bind UI to 127.0.0.1 | Borrowed | Safety on venue Wi-Fi |
| Day 2 Advisor: BM25 over runbooks, withhold answer on weak evidence | Own (Incident Atlas) | Already built and evaluated pattern |
| Day 2 actions behind LangGraph `interrupt` human approval | Own (`D:\bosch-prep\oncall-agent`) | Proposals only; nothing runs unapproved |

**Alternatives considered (why this design):**
| Approach | 4.7M BGL lines inside a 30-min budget? | Same answer every run? | Evidence a judge can check | Knows what is normal for this system? | Verdict |
|---|---|---|---|---|---|
| **Ours: Drain3 templates + statistical/ML detectors, LLM only per template and for explanations** | Yes: one pass, cached; LLM calls = number of templates (hundreds) | Yes (frozen templates, fixed seeds and thresholds) | Yes: template, counts vs baseline, raw lines | Yes: learns the baseline from history | **Chosen** |
| LLM classifies every line or window | No: ~94k calls even at 50 lines per call; tens of hours at ~2 s per call (rough estimate) | No (sampling, prompt sensitivity) | Weak: a free-text reason, can hallucinate | No: sees a snippet, not 214 days of history; "anomalous" is relative to normal frequency | Rejected; we test it on a small sample as a comparison |
| Deep learning (DeepLog LSTM, LogBERT) | Training is possible but uses most of the budget; 4 GB GPU | Mostly (seeded), but opaque | Weak: "prediction loss went up" | Yes | Optional Day 2 comparison; reviews found simple methods competitive on these datasets |
| Hand-written keyword rules (grep ERROR/FATAL) | Yes | Yes | Yes | No: misses quiet new events, floods on routine errors | Rejected; useful only as a baseline row in the results table |

**Comparison experiment (Should):** on a stratified sample of ~200 windows, ask the LLM "anomalous or not?" and compare its precision/recall with our detectors on the same windows. Real numbers for the "why not an LLM" slide.

## 6. Responsible AI & security
- **Where AI is used / not used:** LLM names templates (once each), writes summaries (Day 1) and answers questions (Day 2). Parsing, metrics, detection, scoring and evaluation are deterministic code.
- **How hallucinations are controlled:** LLM sees only a facts JSON; output schema requires evidence IDs; validator rejects unknown numbers/IDs and falls back to the rules summary; template names are checked (variable count, category from a fixed list).
- **Which actions need human approval:** Day 2 recommended actions (restart, scale, clear queue) are proposals only; nothing executes without approval.
- **Safety controls:** read-only on the dataset; UI on 127.0.0.1; every LLM call has a timeout + fallback.
- **Secrets and data handling:** API keys in `.env` (gitignored); raw datasets stay out of git (`data/raw/`); LogHub logs are not anonymised (IPs, hostnames) → mask before sending text to a hosted LLM.
- **Licences:** LogHub data is for research/academic use; AIT repo code is GPL-3.0, so we cite it and re-implement instead of copying.
- **Known limitations:** no CPU/memory/latency metrics in these datasets (resource signals are derived from log categories); datasets come from different systems and years, so cross-dataset correlation is not meaningful (correlation is within a dataset: OpenStack components, BGL nodes/racks, HDFS datanodes).

## 7. Team plan
| Lane | Owner | AI tool (declared on team form) | Folder |
|---|---|---|---|
| L1 Adapters & parser | TBD | TBD | `logpulse/ingest/` |
| L2 Features & detectors | TBD | TBD | `logpulse/detect/` |
| L3 Agent + LLM + validator | Nischay (proposed) | Claude Code | `logpulse/agents/` |
| L4 Dashboard | TBD | TBD | `logpulse/ui/` |
| L5 Evaluation, docs, pitch | TBD | TBD | `docs/`, this file |

**Timeline (Mon; mentor times TBD – confirm):**
| By | Checkpoint |
|---|---|
| 13:30 | Datasets downloaded; LogHub 2k samples parsed by Drain3; parser accuracy vs LogHub templates |
| 14:30 | **Milestone 1:** full demo datasets in SQLite; profile numbers |
| 15:45 | D1–D3 + evidence IDs + evaluator working end to end (ugly UI ok) |
| 16:30 | Dashboard demo path; LLM summary + validator; numbers into §8; update this file |
| ~17:00 | Milestone submission (assumed from earlier event) → 2-min pitch ready |

**Must (Day 1 demo path):** adapters for 2 datasets; Drain3 parsing; SQLite store; D1–D3; evidence IDs; evaluator; dashboard (overview, timeline, anomaly table, evidence drawer, evaluation); rules-based findings.
**Should:** D4–D5; LLM template naming; LLM summary + validator; masking; chronological split.
**Cut today:** correlation, prediction, advisor chat, Docker, auth, live streaming ingestion.

**Time budget: ≤30 min from raw file to flagged anomalies (per dataset).**
| Stage | Target | How |
|---|---|---|
| Read + split header + mask | ≤8 min (BGL) | pandas in 500k-line chunks, whitespace split with a field limit |
| Drain3 | ≤5 min | only distinct masked messages go through Drain3; repeats are a cache lookup |
| SQLite write | ≤3 min | integer columns only (line_no, ts, node_id, template_id, label), one transaction per chunk |
| Features + detectors D1–D3 | ≤3 min | SQL GROUP BY into windows/sessions; numpy/scikit-learn on ~62k windows |
| Margin | ~10 min | |
Rule: time the first 500k lines and extrapolate. If the projection is over 20 min, run on a time slice (first N days) and say so in the demo. Order: OpenStack first (small, full demo working), then BGL, HDFS_v1 only if time allows (Day 2).

**Riskiest piece:** parsing + detection inside the 30-min budget on a 16 GB laptop. Fallback: time slice / AIT pre-processed samples.

## 8. Measured results (ONLY real numbers)
| Metric | Value | How measured |
|---|---|---|
| | | |

## 9. Decisions log (append: time, decision, why)
- 13:10 Mon – Agentic layer: LangGraph orchestrator (fixed graph with conditional edges on Day 1, LLM router for questions on Day 2). Agent 1 uses the LLM to infer unknown log layouts (validated by parse rate) and name templates; Agent 2 uses the LLM to investigate top-K anomalies with evidence tools. Detection itself stays code-only. Hosted LLM needed for reliable tool calling; Ollama + rules as fallback.
- 13:00 Mon – Parser: Drain3 learn → freeze → match with a message cache; 30-min budget per dataset; LLM-per-line classification rejected (time, determinism, no notion of "normal"); LLM-vs-detectors comparison on ~200 sampled windows planned.
- 12:55 Mon – Datasets: BGL (infrastructure) + OpenStack (cloud) for the demo, HDFS_v1 as the generalisation run; LogHub 2k samples (16 systems) for parser accuracy.
- 12:40 Mon – Bosch gave datasets: LogHub + AIT anomaly-detection-log-datasets. Architecture reworked around them: dataset adapters, session/window grouping, 5 detectors (3 from the AIT review), label-based evaluation, LLM template naming. Parser = Drain3; ground-truth templates used only to measure it.
- 12:35 Mon – Agents: decide only after Bosch's dataset + instructions arrive. Store: SQLite default; DuckDB only if a dataset is too big. CrewAI not planned (LangGraph gives explicit flow, interrupts, checkpointing).
- 12:25 Mon – Repo = nischay1277/bosch-hackathon-18 (created by Nischay). Open choices: UI stack, LLM provider, which agents to build.
- 12:15 Mon – Problem = LogPulse. Day 1 scope = Eyes only. Grounded-by-evidence design borrowed from earlier BGSW on-call teams and own oncall-agent / Incident Atlas / TenantGuard.

## 10. Demo script (≤90 s, Day 1 checkpoint)
1. Dataset picker (e.g. BGL = infrastructure, HDFS = application): lines, time span, components/nodes, levels, number of templates, parser accuracy vs ground truth.
2. Timeline: volume, error rate and per-category counts per window; anomaly markers.
3. Click the top anomaly → which detectors fired, score, reason; evidence drawer shows the raw log lines and the window vs baseline.
4. Early signals: anomalies flagged before a labelled failure burst, with lead time (BGL).
5. Findings: 3–5 insights, each with evidence IDs; click an ID → raw lines. Toggle "no LLM" → same facts from rules.
6. Evaluation panel: precision / recall / F1 per detector and for the vote, from §8.

## 12. Datasets
**Given by Bosch:** LogHub (`github.com/logpai/loghub`, files on Zenodo record 3227177) and AIT `ait-aecid/anomaly-detection-log-datasets` (parsing, sampling and simple-detector scripts for HDFS, BGL, OpenStack, Hadoop, Thunderbird, ADFA, AWSCTD; small pre-processed samples in the repo).

**LogHub labelled datasets (from the LogHub README):**
| Dataset | Type | Time span | Lines | Raw size | Labels | Use for us |
|---|---|---|---|---|---|---|
| HDFS_v1 | Application (distributed file system) | 38.7 h | 11,175,629 | 1.47 GiB | per block (session) | Day 1 app demo; session detectors |
| BGL | Infrastructure (Blue Gene/L supercomputer) | 214.7 days | 4,747,963 | 708.76 MiB | per line | Day 1 infra demo; time windows; Day 2 prediction + lead time |
| OpenStack | Cloud infrastructure (nova components) | N.A. | 207,820 | 58.61 MiB | per instance | Day 2 cross-component correlation |
| Hadoop | Application (MapReduce jobs) | N.A. | 394,308 | 48.61 MiB | per job, fault types (LogHub issue #56 notes label caveats) | Day 2 root-cause categories |
| Thunderbird | Infrastructure (supercomputer) | 244 days | 211,212,192 | 29.60 GiB | per line | Too big for the laptop; skip |
Unlabelled but useful for exploration: Linux, Apache, OpenSSH, Zookeeper, Spark (LogHub 2k samples).

**Reference numbers (the AIT repo's own, NOT ours):** on HDFS (Xu version, their 1% training split), their count-vector clustering with idf reached F1 ≈ 0.958, new-event detection F1 ≈ 0.527, 2-gram F1 ≈ 0.854. We compare against these only on the same split and say so.

**Evaluation protocol (how we keep results honest and repeatable):**
- 2k-line samples are used **only** to measure the parser (they ship with ground-truth templates). Detection runs on the **full** dataset.
- Parser accuracy, two levels: (a) breadth: grouping accuracy on the 16 LogHub 2k samples (2,000 hand-labelled lines each, the standard benchmark from Zhu et al., ICSE-SEIP 2019); (b) depth: grouping accuracy on the **full** BGL / OpenStack, using the AIT repo's templates (built so every line matches exactly one template) as the answer key. Plus a template-growth curve: template count should level off as lines are read.
- Scale plan: stream files in chunks (e.g. 100k lines); Drain3 is online, so memory holds only the templates; batch inserts into SQLite; store parsed fields + file/line number, not the raw text (raw lines are read from the file when evidence is opened). Time the first 100k lines and extrapolate before running the full file.
- Detectors learn "normal" and flag deviations (unsupervised / semi-supervised), so class imbalance does not skew training. It does skew metrics, so we report precision, recall, F1 and MCC, never accuracy alone, and we never rebalance the test set.
- Splits: (a) the AIT protocol (≈1% of normal sequences for training) so our numbers are comparable with theirs; (b) a **chronological** split (learn on the earlier period, test on the later one) because a real system only knows the past. Before running, we print the anomaly ratio in each part and flag a split that is badly lopsided.
- Consistency: thresholds are chosen on the training/validation part, then frozen; fixed Drain3 config with saved template state (stable template IDs); fixed `random_state` for IsolationForest; anomaly IDs are hashes of (dataset, unit, window, detectors), so reruns give the same IDs; a rerun-and-diff check must show zero changes; results over several forward time folds reported as mean and spread. The LLM is not in the detection path.
- Metrics. Parser: grouping accuracy (GA), F1 of grouping accuracy (FGA), parsing accuracy (PA, exact template match), template-growth curve, lines/second. Detection: precision, recall, F1, MCC, false alarms per day, PR-AUC for scored detectors. Early warning: lead time (minutes before a labelled failure burst), % of failures with at least one earlier signal. LLM layer: validator pass rate, template-naming check pass rate. Consistency: rerun diff = 0, spread across time folds.
- Parser upgrade path: Drain3 first (baseline); then an LLM refinement step called once per new template and cached (the idea behind recent LLM-based parsers such as LILAC). Keep it only if GA/PA on the 16 LogHub 2k samples improves.
- One model per dataset (templates and normal behaviour are system-specific; we never pool datasets into one training set). Learning curve: train on 1 / 5 / 10 / 25 / 50% of the normal period and plot F1; if it levels off, more training data would not help. A third dataset (HDFS_v1) is a **generalisation** run: same pipeline, new adapter, no code changes.
- Data problems we check and report, not hide: unparsed-line rate, out-of-order timestamps, duplicates, label conflicts (identical sequences labelled both normal and anomalous; the AIT analysis found 14 such sequences in HDFS), and LogHub vs original-source label differences (noted by AIT for BGL).

**Gaps (tell judges honestly):** no CPU/memory/latency metrics; no service-version/environment/dependency fields (Day 2 enrichment will use a small hand-written topology file per dataset, labelled as our assumption); datasets are from different systems, so "application + infrastructure" correlation happens inside one dataset, not across them.

## 13. Architecture review brief (for other LLMs / tools evaluating or upgrading this design)
**Prompt to paste with this file:**
> You are reviewing the LogPulse architecture in §4–§7 and §12 of this file. Judge it against the Bosch problem statement in §2 and the constraints below. For each weakness, give (1) the problem, (2) a concrete fix, (3) its cost in hours and (4) whether it fits Day 1 or Day 2. Do not suggest anything that breaks a constraint. Do not invent numbers; mark any estimate as an estimate. Keep what already works; propose changes, not a rewrite.

**Hard constraints:**
- Hardware: one laptop, 16 GB RAM, RTX 3050 4 GB, Windows 11; D: drive for all data (68 GB free).
- Time: Day 1 ends at the milestone submission (~17:00 Mon, assumed); ≤30 min from raw file to flagged anomalies per dataset.
- Data: only the Bosch-given sources (LogHub, AIT repo). No CPU/memory/latency metrics in them.
- Detection must be deterministic and explainable; numbers shown to judges come from code, never from the LLM.
- 3–5 agents required by Bosch; LangGraph is the chosen framework.
- LLM: local Ollama llama3.2 3B available; hosted provider TBD.

**Questions we want reviewed:**
1. Are D1–D5 the right detectors for BGL (time windows) and OpenStack (sessions)? Anything simpler or stronger that fits the budget?
2. Is the parser plan (Drain3 learn/freeze/match + LLM layout inference + LLM template naming) the best we can do in a day? Is an LLM refinement step (LILAC-style) worth it?
3. Are the agents doing real decisions, or would judges see them as wrappers? What would make Agent 2's investigation stronger?
4. Is the evaluation protocol (AIT split + chronological split, precision/recall/F1/MCC, lead time, learning curve) sound? Any leakage we missed?
5. What is the biggest risk to the 13:00–17:00 build window, and the fallback?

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
