# PROJECT CONTEXT: LogPulse – Predictive Incident Intelligence
Bosch BGSW AI Hackathon, VIT Chennai (Mon 7 – Tue 8 Dec 2026).
Repo: https://github.com/nischay1277/bosch-hackathon-18 (local `D:\bosch\logpulse`, branch `main`).

**What this file is:** the single source of truth for the project. Give it to any LLM to continue the work or build the pitch.
**Rule for any LLM reading this:** use only facts written here. Numbers come **only** from §9. If a value is missing, write "TBD". Never invent results.
**Update §0, §9 and §10** whenever a phase finishes.

---

## 0. Live status
| Field | Value |
|---|---|
| Architecture | v1.0 locked Mon 14:25; **v3 (Milestone 3) built Tue night**, see `docs/ARCHITECTURE-V3.md`; **v4 adopted Tue 10:30** (merged with the second team repo), target in `docs/ARCHITECTURE-V4.md`, build order in its §6 |
| Current phase | Milestone 3 done (Phases 3 + 4 incl. MCP server): incident graph (Correlation, Prediction, Advisor agents + Critic + human approval), risk predictor, Orchestrator chat agent, MCP server; dashboard in simple + technical views. Demo prep: `docs/DEMO-BRIEF-M3.md`. Team walkthrough on real logs: `docs/WALKTHROUGH.md`. Next: Phase 5 + v4 build steps |
| Works end-to-end (verified live) | `python -m logpulse.cli run --dataset all --thread <id>`: Orchestrator → Parser agent → ingest → Log Analysis → Critic (≤2 rounds) → gate → `findings.json`, no LLM key needed; resume by thread id verified. UI: `streamlit run logpulse/ui/app.py` (127.0.0.1) |
| Simulated / mocked (say so in the demo) | Unlabelled datasets (Windows, HealthApp, OpenSSH, Proxifier) are scored with **injected SYNTHETIC anomalies**. Parser agent: saved layouts are reused; the LLM layout proposal is shown live but not adopted |
| LLM provider + API key | Local Ollama, no key: `LLM_MODEL=ollama:llama3.2` (fast single steps) + `LLM_MODEL_REASONING=ollama:qwen2.5:7b` (agents). Empty `LLM_MODEL` → every agent runs its rules path |
| Open decisions | Parser accuracy only on HDFS (official templates), since we use only the BGSW archives and no LogHub 2k samples. Team to confirm (§10, 14:40) |

## 1. One-line pitch
LogPulse learns what "normal" looks like in each system's logs, flags what is different with the exact log lines as proof, and (Day 2) predicts and explains incidents before they happen. ML does the detecting, LLM agents do the reasoning, and code checks every number.

## 2. Problem statement (from the Bosch slides)
> Build an AI agent or a system of collaborating agents that analyses historical application and infrastructure log data to identify abnormal behaviour, detect emerging issues and predict potential system failures before they occur.

Solution flow on the slide: Understand logs → Detect anomalies → Correlate events → Predict failures → Recommend actions.

**Day 1 – "Build the System's Eyes"**
1. Ingest & explore: load data; explore formats; understand sources, services, time range.
2. Parse & structure: clean, normalise; extract timestamp, service, level, message; queryable format.
3. Key events & metrics: errors, warnings, restarts, timeouts; baseline volume and error rate; trends.
4. Detect early anomalies: threshold / statistical / ML; error spikes; early-warning signals **with evidence (log lines, metrics, time window)**.
5. Summarise insights to feed Day 2.
- **Milestone 1 (Setup & Exploration):** dataset loaded and explored; format and structure understood; key services, events, metrics identified.
- **Milestone 2 (Anomaly Detection):** build the **Log Analysis Agent**; detect unusual patterns and error spikes; early-warning signals with evidence.
- **Day 1 checkpoint:** *"Show us how you explored the logs, what key patterns you found, and what early signals indicate risk."*

**Day 2 – "Build the System's Brain & Advisor"**
Correlate & enrich events, build a timeline → predict incidents, score High/Medium/Low → actionable recommendations with confidence and impact → **Advisor Agent** answering natural-language questions with evidence → end-to-end demo with dashboard.
- **Milestone 3:** Correlation and Prediction agents; explainable recommendations.
- **Day 2 checkpoint:** *"Show the end-to-end working solution that correlates, predicts and recommends with clear evidence."*

**Deliverables:** working prototype; **multi-agent (at least 3–5 agents)**; dashboard; predictions with explanation; ≤5-min presentation.
**Stretch:** root cause with an evidence graph; time-to-failure; NL queries; LangGraph/CrewAI.
**Judging criteria:** not on the slides → **ask the mentors.**

## 3. How it works, in plain words (know this by heart)
1. **Split each line** into header (time, component, level) and message. One small *adapter* per system knows its layout.
2. **Templates:** Drain3 turns millions of messages into a few hundred *event types* by replacing the changing parts with `<*>`.
   `Failed password for invalid user admin from 1.2.3.4 port 22` → `E5: Failed password for invalid user <*> from <*> port <*>`
3. **Chunk** the lines: by **session** (HDFS block ID) or by **time window** (e.g. 5 minutes) for the others.
4. **Count table:** one row per chunk, one column per event type, plus totals and error counts. *Everything after this uses this table, and it looks the same for all 6 systems.*
5. **Learn normal** from the earliest 60% of the timeline, separately per system.
6. **Flag what's different:** new event type, spike, unusual mix (IsolationForest). None of these need labels, so they work on all 6 systems.
7. **Prove it:** on HDFS and BGL, compare with the labels (precision, recall, F1). Also train a supervised model there (LightGBM). On the 4 unlabelled systems, insert fake anomalies and check we catch them, and say so.
8. **Explain each flag:** which event types drove it (SHAP), the raw log lines, and what would make it normal (counterfactual).
9. **Agents (LangGraph + LLM)** sit on top: they decide what to run, investigate the top flags, write findings, and a Critic checks every claim. The LLM never produces a number.

## 4. Architecture
**v4 target (adopted Tue 10:30):** `docs/ARCHITECTURE-V4.md`. One supervisor graph for alerts and questions, specialists in parallel where independent, Critic + code gate, human approval, feedback memory. The text below describes v1–v3, which v4 extends.

**Two axes**
- **Agents are horizontal:** the same agents handle every dataset. Each does one step of the job.
- **Models are vertical:** each dataset has its own *system bundle*: adapter, frozen Drain3 templates, baseline, thresholds and trained models in `artifacts/<dataset>/`. Every tool takes `dataset=` and loads only that bundle. Datasets are never pooled.

**Principle: agents decide, tools compute, code gates.**

```
User / Streamlit dashboard
   |
[Orchestrator agent] plan -> code checks plan order -> run; replan on failure (max 2); default plan if LLM is down
   |
[Parser agent]        ReAct: sample lines -> propose layout -> test (>=99% parse or retry, max 3) -> Drain3 -> name templates
   |                  -> Parquet + DuckDB
[Log Analysis agent]  ReAct: read profile -> choose grouping, window, detectors (from a registry)
   |                  -> run detector tools -> investigate top-K -> draft findings with evidence IDs
[Critic agent]        checks each claim against evidence -> "revise" (max 2 rounds) or "approved"
   |
[Code gate]           every number and ID exists? -> pass: findings + dashboard + trace | fail: rules-only summary
--- Day 2 ---
[Correlation agent] -> [Prediction agent] -> [Advisor agent] (RAG over runbooks, actions need human approval)
All Day 2 output also goes through the Critic and the code gate.
```

**Agents**
| Agent | Day | Pattern | What the LLM decides | Tools (code) | Limits |
|---|---|---|---|---|---|
| Orchestrator | 1 | Plan-and-execute supervisor | Step plan for the goal | agent registry, run manifest | plan must pass dependency check; max 2 replans |
| Parser | 1 | ReAct | Header layout of a new format; template names + categories | `sample_lines`, `test_layout`, `run_drain`, `save_template_names` | ≥99% parse rate; max 3 tries; names checked by code |
| Log Analysis | 1 | ReAct + tools | Grouping, window size, which detectors; which anomalies to investigate | `profile`, `run_detector`, `score_on_validation`, `get_anomalies`, `get_raw_lines`, `compare_to_baseline`, `explain_shap`, `counterfactual` | configs only from registry; top-K ≤ 20; max 8 tool calls per anomaly |
| Critic | 1 | Reflection | Is each claim supported, overstated, or missing evidence? | `get_evidence`, `recompute_stat` | max 2 rounds; code gate is final |
| Correlation | 2 | ReAct | Which event chains matter | timeline, co-occurrence, Granger / PCMCI (within one dataset) | shown as "precedes and predicts", never "proves" |
| Prediction | 2 | Tool use | Horizon; explains the risk | next-window model (LightGBM + SHAP), lead time | metrics shown beside every prediction |
| Advisor | 2 | ReAct + RAG | Answers questions; ranks actions | all read tools, BM25 runbook search | actions are proposals; LangGraph `interrupt` for approval |

**Stack**
| Concern | Choice |
|---|---|
| Language | Python 3.12, Windows 11 |
| Parsing | Drain3 + one adapter per dataset |
| Data store | **Parquet files + DuckDB** (analytics on millions of rows) |
| Agent state | **SQLite**: LangGraph checkpointer (`langgraph-checkpoint-sqlite`), memory, feedback; trace also as JSONL. Durable resume: rerun with the same `thread_id` continues from the last finished agent step |
| Resilience | Chunk-level resume in the pipeline (numbered Parquet parts + `_done` marker); durable agent resume (above); per-agent rules fallback; Docker compose only in Phase 5 |
| ML | scikit-learn (IsolationForest), LightGBM, SHAP; statsmodels / tigramite on Day 2 |
| Agents | LangGraph (graph, ReAct agents, checkpointer, interrupt) + `langchain-core` for LLM and tool wiring |
| Tool protocol | Plain Python tools on Day 1; the same tools as an **MCP server** on Day 2 |
| LLM | Hosted model with tool calling via a LangChain provider package (**TBD**); Ollama only as a fallback |
| UI | Streamlit + Plotly, bound to 127.0.0.1 |

**LLM access:** LangChain is a library, not an LLM. It talks to a provider through a package (`langchain-anthropic`, `langchain-openai`, `langchain-google-genai`, `langchain-ollama`…), and the provider needs its own API key in `.env`. All code gets the model from one place, `agents/llm.py`, via `init_chat_model("<provider>:<model>")`, so switching provider is a one-line change in `.env` (`LLM_MODEL=…`). Fallback: local Ollama; if no LLM is reachable, the rules-only path runs.
**Until the key is supplied:** `LLM_MODEL` is unset, `get_llm()` returns `None`, the Orchestrator uses its default plan, and the Parser, Log Analysis and Critic agents use their rules path. Phases 0–1 never need the LLM, so nothing is blocked.

**Parser agent design:** `docs/PARSER-AGENT.md` (layout proposal, tests, fallback, template naming).

**Single-writer rule:** only the pipeline writes Parquet. Agents and the dashboard open DuckDB **read-only**.

## 5. Datasets (all 6 LogHub system types)
| System type | Dataset | Lines | Raw size | Labels | Chunk by | Mode |
|---|---|---|---|---|---|---|
| Distributed | HDFS_v1 | 11,175,629 | 1.47 GiB | per block (`anomaly_label.csv`) | session (block ID `blk_…`) | unsupervised + supervised |
| Supercomputer | BGL | 4,747,963 | 708.76 MiB | per line (first field `-` = normal) | time window | unsupervised + supervised |
| Operating system | Windows (first ~2M lines only) | 114,608,388 total | 26.09 GiB total | none | time window | unsupervised |
| Mobile | HealthApp | 253,395 | 22.44 MiB | none | time window | unsupervised |
| Server | OpenSSH | 655,146 | 70.02 MiB | none | time window | unsupervised (+ rule pseudo-labels) |
| Standalone | Proxifier | 21,329 | 2.42 MiB | none | time window | unsupervised |

- Source: LogHub (github.com/logpai/loghub). **We use only the archives already in `D:\data-bosch\BGSW`** (`BGL.zip`, `HDFS_v1.zip`, `HealthApp.tar.gz`, `Proxifier.tar.gz`, `SSH.tar.gz`, `Windows.tar.gz`), read in place as streams; no other downloads. `HDFS_v1.zip` also holds `preprocessed/` (`anomaly_label.csv`, `HDFS.log_templates.csv`, `Event_traces.csv`). The AIT `anomaly-detection-log-datasets` repo was also given by Bosch (GPL-3.0: reuse ideas, never copy code).
- **Windows:** stream the archive and stop after ~2M lines; never unpack all 26 GiB. Fallback for the OS type: Linux (25,567 lines).
  Our `Windows.tar.gz` is a **partial download** (1.00 GB of ~1.7 GB; checked 15:00 Mon): 67,785,836 lines readable before "unexpected end of data". The first 2M lines span 2016-09-28 04:30 → 2016-10-25 14:32, never go back in time, and include 3,725 lines without a timestamp (continuations, attach to the previous line). Line 1 starts with a UTF-8 BOM; lines end in `\r\n`. Later in the file timestamps jump back (e.g. 2016-02-15), so never read past the slice without sorting. The reader must catch the truncation error and log it in `profile.json`.
- Parsing quirks to handle: OpenSSH and Proxifier timestamps have **no year** (assume one, say so); HealthApp uses `YYYYMMDD-HH:MM:SS:ms|component|pid|message`.
- Parser ground truth: the LogHub 2k-line samples are **not** used (not in the BGSW archives). Proposal: grouping + parsing accuracy on HDFS against the official `HDFS.log_templates.csv`; the other 5 report template count, template-growth curve and unmatched rate.

## 6. Evaluation protocol (keeps results honest)
- **Chronological split per dataset:** train 60% (learn normal) / validation 20% (pick thresholds) / test 20% (report). Never tune on test. Print the anomaly ratio in each part.
- **Labelled (HDFS, BGL):** precision, recall, F1, MCC, false alarms per day, PR-AUC for scored detectors. Never accuracy alone. Compare unsupervised detectors vs supervised LightGBM.
- **Unlabelled (4 sets):** inject synthetic anomalies into the test split (error burst, unseen event type, volume spike) and report detection rate. OpenSSH also gets rule pseudo-labels (failed-login bursts). **Always labelled as synthetic or pseudo, never as real accuracy.**
- **Parser:** grouping accuracy and parsing accuracy on the 2k samples; template-growth curve.
- **Explanations:** faithfulness (removing the top SHAP event types must drop the score); share of narrative sentences the Critic/gate can tie to evidence.
- **Repeatability:** fixed Drain3 config, `random_state=42`, frozen thresholds, anomaly_id = hash(dataset, unit_id, start, end, detectors); a rerun must diff to zero.
- **Data problems are reported, not hidden:** unparsed-line rate, out-of-order timestamps, duplicates, label conflicts.

## 7. Responsible AI & security
- LLM is used for planning, layout inference, template naming (once per template), investigation, critique and explanations. **Parsing, metrics, detection, scoring and evaluation are deterministic code.**
- Hallucination control: LLM sees only a facts JSON; outputs need evidence IDs; validator rejects unknown numbers/IDs; rules-only fallback.
- Bounded autonomy: tool allowlists, step limits, timeouts, Pydantic-typed outputs; plan checked against a dependency graph.
- Human approval for every Day 2 action (restart, scale, block IP); nothing executes.
- Secrets in `.env` (gitignored); raw data stays out of git; **mask IPs and hostnames before text goes to a hosted LLM**; UI on 127.0.0.1.
- Limits to say out loud: no CPU/memory/latency columns in these logs (resource signals come from event categories); datasets are from different systems and years, so correlation is only *within* a dataset; Windows is a slice; 4 systems have no real labels.

## 8. Plan
Work is done **phase by phase**, in the order below. A phase starts only when the team asks for it. The full checklists are in `CLAUDE.md`.
| Phase | Day | What | Done when |
|---|---|---|---|
| 0 Setup | 1 | Repo skeleton, schema, archive reader, CLI | First 2,000 Proxifier lines parse |
| 1 Milestone 1 | 1 | Adapters, Drain3, Parquet, profiles, count tables, timeline UI | All 6 datasets profiled with real numbers |
| 2 Milestone 2 | 1 | Detectors, evidence, evaluator, SHAP, Log Analysis + Critic agents, UI | Day 1 demo (§11) runs live |
| 3 Milestone 3a | 2 | Correlation + Prediction agents, causal tool, risk + lead time | Event chains + risk scores with metrics |
| 4 Milestone 3b | 2 | Advisor agent, runbooks, human approval, MCP server | Grounded Q&A; actions wait for approval |
| 5 Final | 2 | End-to-end dashboard, rehearsal, pitch | Day 2 checkpoint answered live |

**Processing order:** OpenSSH (small, builds the pipeline) → BGL (labels) → HealthApp, Proxifier → HDFS_v1 → Windows slice.
**Budget:** ≤30 min from raw file to flags per dataset. Time the first 500k lines; if the projection is over 20 min, use a time slice and say so. A crashed parse restarts from the last finished chunk, not from line 1.
**Cut order if late:** D4 n-gram → LLM template naming → LightGBM → D5 + SHAP. Never cut D1–D3, evidence IDs or the evaluator.
**Team split:** one project for now; split into roles when asked.

## 9. Measured results (ONLY real numbers)
| Metric | Dataset | Value | How measured |
|---|---|---|---|
| **M3 08 Dec** Agent triage downgrade value (60 flagged BGL test windows, real labels) | bgl | agent removed 2 of 15 real anomalies to drop 1 of 45 false alarms; always-confirm and rules: 15 of 15 kept, 0 of 45 removed; same on llama3.2 and qwen2.5:7b → downgrades now go to a human | `python -m logpulse.eval.agent_eval --dataset bgl --n 60 --model ...` → `artifacts/bgl/agent_eval_*.json` |
| **M3** Risk predictor, next 60 min after a 10-min slot with no alert | bgl | recency table chosen on validation (PR-AUC 0.1233 vs LightGBM 0.106); test PR-AUC 0.2103 vs base rate 0.1374; High band P 0.2347 R 0.4943; 34 of 123 alert onsets warned before, median lead 50 min. Next 240 min: PR-AUC 0.4544 vs base 0.3527 | `python -m logpulse.detect.predict --all` → `artifacts/bgl/predictor.json` |
| **M3** Prediction framings that failed (kept for honesty) | bgl, hdfs | per-midplane quiet window → alert within 30 min: test PR-AUC 0.0305 (base 0.0052), F1 0.025; system LightGBM H=60: F1 0.270 vs "alert in last 6 h" rule 0.301; precursor event types: none kept lift on test (combined precision 0.116 < base 0.137); HDFS first 5 events: F1 0.825 but caught blocks are already finished (no lead time) | `logpulse/eval/predict_framings/*.py` |
| **M3** Incident graph, rules vs qwen2.5:7b vs llama3.2, 6 High test incidents per system | all 6 | links kept/proposed rules · qwen · llama: openssh 13/24 · 18/24 · 18/24; proxifier 22/24 · 24/24 · 23/24; healthapp 12/24 · 12/32 · 12/28; bgl 13/24 · 17/34 · 15/28; windows 0/14 · 0/35 (qwen); hdfs 12/12 · 12/12. Chains openssh 4 · 6 · 6 of 6. Watch margin (hit − chance) rules · qwen · llama: openssh +0.25 · +0.32 · +0.27; proxifier +0.71 · +0.91 · +0.91; healthapp +0.52 · +0.56 · +0.54; bgl −0.04 · −0.02 · −0.03; windows +0.67 · +1.00 (qwen). Critic fixes on 4 systems: qwen 3, llama 13. Median s/incident: rules ~2, qwen 49–74, llama 18–45 | `python -m logpulse.eval.incident_eval --n 6` → `artifacts/incident_eval_<model>.json` |
| **M3** MCP server | — | 9 tools over stdio; Orchestrator answers through MCP identical to in-process on the tested questions; made-up ids / bad datasets return isError; no raw IPv4 in evidence output | `tests/test_mcp_server.py` |
| **M3** Chat agent routing, 22 questions (16 tuned on + 6 held out) | all 6 | qwen2.5:7b 21/22 (named 8/8, plain 8/8, held-out 5/6) vs rules 18/22 (8/8, 6/8, 4/6); 0 made-up ids used; 21/21 LLM answers passed the gate; median 23.7 s vs 0.15 s | `python -m logpulse.eval.chat_eval` → `artifacts/chat_eval_qwen2.5-7b.json`; routed = the expected tool was among the calls |
| **M3** Walkthrough, real OpenSSH alert A-bd751967d5c3e51c, qwen2.5:7b + llama3.2 | openssh | whole run 138.6 s; incident team 87.1 s, 4 links kept / 0 rejected, 3 actions proposed (High confidence), paused for approval; chat routed to explain + runbook, gate passed. **Two sentences had real numbers with the wrong label and still passed the gate** ("1267 error lines" for 1267 lines; "above threshold" for 1.26 vs 3.5) | `python -m logpulse.eval.walkthrough` → `artifacts/walkthrough.json`; `docs/WALKTHROUGH.md` |
| **M3** Tests | — | 21 pass (safety rules, incident agents, MCP protocol + guardrails, every dashboard tab in both views, incident flow with a human decision) | `pytest -q tests` |
| **M3** Ollama unreachable | — | incident graph completes on the rules path in 5.4 s (15.5 s before the health check); chat answers in about 5 s | manual test with `OLLAMA_HOST=http://127.0.0.1:9` |
| **NIGHT 23:30 Mon (supersedes the FINAL proxifier row)** SYNTHETIC injection | proxifier | mean detection 0.785 / FP rate 0.07 (error burst 1.0 · new event 1.0 · volume 0.14 · mix 1.0) | run `n1-proxifier-b`: host:port masked in Drain3 + automatic new-event-type rule |
| LLM comparison (Parser layout on proxifier, first 20,000 lines; 10-log demo) | — | llama3.2 3B: layout 0/3 tries pass · qwen2.5 7B: layout 0/3 pass (82–135 s per try); 10-log demo 11.7–22.4 s per run, LLM verdicts accepted, gate blocked one invented '70%' | `parser_agent.dry_run_llm`, `agents/live.run_live` on `demo_samples.json` |
| **FINAL 17:35 Mon (supersedes older rows below)** HDFS test | hdfs | LightGBM P 0.9988 · R 0.9946 · F1 0.9967 · MCC 0.9967 · PR-AUC 0.9982; any detector F1 0.9699 | run `m2-final`, `evaluation.json`, llama3.2 agents |
| **FINAL** BGL test (17,736 midplane × 30-min units, 21.84% anomalous) | bgl | LightGBM P 0.381 · R 0.9688 · F1 0.5469 · MCC 0.4398; Medium-and-up F1 0.5466 · MCC 0.4396; any detector F1 0.4257 | run `m2-final-bgl`; BGL new event type = not seen in a training unit |
| **FINAL** SYNTHETIC injection (mean detection / FP rate on untouched test units) | unlabelled | windows 0.51 / 0.13 · healthapp 0.775 / 0.037 · openssh 0.91 / 0.0263 · proxifier 0.7663 / 0.7326 (drift: 16 h train vs months of test) | run `m2-final`, `eval/inject.py` |
| **FINAL** Parser agent LLM path | proxifier | llama3.2 (3B) failed 3/3 tries (invalid layout / JSON) on the first 20,000 lines → built-in adapter kept; all 6 saved layouts are built-in | `parser_agent.dry_run_llm`, 17:31 Mon |
| Full parse (lines / header split % / templates learned + new / seconds) | proxifier 21,329 / 99.958 / 28+15 / 0.7 · openssh 655,147 / 100 / 43+5 / 9.4 · bgl 4,747,963 / 99.274 / 354+806 / 74.3 · healthapp 253,395 / 100 / 172+31 / 3.1 · hdfs 11,175,629 / 100 / 43+3 / 161.1 · windows 2,000,000 (max_lines) / 100 / 363+53 / 45.5 | `parse_stats.json` per dataset, Drain3 learn on first 60% of lines → freeze → match, chunked 200k, 16:00 Mon |
| Units (train/val/test) | hdfs 575,061 sessions (345,036/115,012/115,013) · bgl 5,775 × 30 min · openssh 4,377 × 5 min · healthapp 2,298 × 5 min · proxifier 857 × 1 min · windows 499 × 10 s (bursty: 2M lines in 172 active minutes) | `units.parquet`, chronological 60/20/20 |
| HDFS test (115,013 sessions, 1.46% anomalous) | LightGBM P 1.0 · R 0.9946 · F1 0.9973 · MCC 0.9973 · PR-AUC 0.9982. Ensemble (any detector) F1 0.9961, MCC 0.9961. Unsupervised alone weak at the frozen limit (D2 PR-AUC 0.72, D5 0.75, but ties at the 99.5th-percentile limit → almost no flags) | `evaluation.json`; thresholds frozen on train (unsupervised) / validation F1 (LightGBM); test never tuned on |
| BGL test (1,155 × 30-min windows, 13.4% anomalous) | Ensemble any: P 0.23 · R 0.7226 · F1 0.3489 · MCC 0.2399. High only: P 0.6706 · R 0.3677 · F1 0.475 · MCC 0.4435. Best single D1 (new event types) F1 0.4903 · MCC 0.4414; LightGBM F1 0.3403 | same |
| SYNTHETIC injection (50 test units per type; mean detection / false-positive rate on untouched test units) | openssh 0.51 / 0.078 · healthapp 0.645 / 0.039 · proxifier 0.485 / 0.035 (after the Critic dropped D5) · windows 0.26 / 0.13. New event type caught 100% everywhere; volume spikes weak on bursty logs (Windows 2%, HealthApp 8%) | `eval/inject.py` with frozen `detectors.pkl`; injected rows marked synthetic |
| Critic loop | proxifier: D5 flagged 25.4% of units after training → dropped and re-run → FP rate 54.1% → 3.5%. bgl: LightGBM flags 23.9% after training → kept (supervised), reported as a caveat | `runs/m2-all.jsonl`, `analysis.json` |
| Parser accuracy vs official HDFS templates (first 500k lines) | grouping accuracy 0.7847 · parsing accuracy 0.785 (25 of 29 official templates seen, 35 predicted) | `python -m logpulse.cli accuracy --dataset hdfs`; PA compares literal words (official templates fold spaces/dots into `[*]`) |
| Rerun diff | 0 rows differ on all 6 datasets (agent run vs two reruns) | `eval/rerun_diff.py` → `artifacts/rerun_diff.json` |
| Header split % / templates (Milestone 1 notebook slice: small files full, big files first 300k lines) | openssh 100 / 43 · bgl 100 / 141 · healthapp 100 / 202 · proxifier 99.96 / 43 · hdfs 100 / 31 · windows 100 (+200 continuation lines) / 131 | `notebooks/milestone1_facts.ipynb`, Drain3 with raw-message cache, 15:40 Mon |
| Templates in the first 2,000 lines | Proxifier | 7 templates, 100% header split, 0.03 s | `python -m logpulse.cli parse --dataset proxifier --sample` (Drain3 sim_th 0.4, depth 4, masks BLK/IP/HEX/NUM), 15:19 Mon |
| Team chat speed | rules path 0.1–2.8 s a turn (10 turns, 6 systems); Ollama qwen2.5:7b 7–20 s a turn; browser, OpenSSH demo alert: 'Which anomaly is causing this?' 11.2 s, follow-up 'What will happen next?' 10.5 s, both gate passed, follow-up kept the alert | `D:/scratch/team_smoke.py` (rules + `--llm`), version B UI Tue 12:45; laptop RTX 3050 |
| Demo example per system (forecast check) | one serious alert per system with a kept link: OpenSSH 1 min, 3.95x; BGL 10 min, 73.99x; HDFS 10 min, 28.08x; Proxifier 10 min, 17.62x; HealthApp 5 min, 17.94x (all p < 0.001); Windows: no kept link in its 6 serious alerts. Forecasts that came true: Proxifier (event in 1% of such windows anyway), HealthApp (9%), OpenSSH (41%); BGL 3 checked, none came true | `python -m logpulse.eval.demo_examples` → `docs/demo_examples.json`, Tue 12:49 |
| Forecast check, OpenSSH demo alert | 3 of 3 watched events appeared within their window; they also appear in 41–59% of any window that long in the 72 h before, so this alert's forecast is weak evidence | `GET /api/m3/openssh/A-bd751967d5c3e51c` (next_appearance on the log after the alert) |

## 10. Decisions log (newest first)
- 14:30 Tue – **Version B simplified + Try 10 log lines** (user: pages too dense for presenters). AI models stated in the UI: Ollama `qwen2.5:7b` (chatbot supervisor + writer, incident agents), `llama3.2` (parser agent, orchestrator, log analysis, naming); Groq is used for the single-dataset chatbot (HDFS live assistant), not in this build; correlation/prediction/forecasting numbers come from code (the LLM picks pairs and words results); How page shows one flowchart per agent.
- 13:00 Tue – **Team chat built + second UI** (user: keep the chatbot design, 6 datasets, Ollama; teammates prefer their frontend, so two versions to compare). Version A = Streamlit; version B = React `web/` (their look, our pages) on `logpulse/api/web.py`. Both call `agents/team.py`. Milestone 3 shown under separate headings (10 log lines, correlation, prediction, forecasting, chatbot). Team picks A or B.
- 10:30 Tue – **Architecture v4 adopted** (user decision). Compared our repo with the second team repo `pavithra2870/LogPulse` (HDFS + OpenStack; FastAPI + React + Groq; supervisor + 4 specialists). Base stays ours: all 6 BGSW systems, MCP, approval `interrupt`, local Ollama, masking. Their ideas are re-implemented in our code: HDFS early warning, supervisor with parallel specialists + one review round, chat memory, stricter gate, common factors / similar past / impact / log search tools, live agent progress, eval categories. Not taken: OpenStack (not in the BGSW archive), Groq (logs would leave the laptop), React. Streamlit + Ollama kept: the real difference is speed (theirs ~7 s for 11 investigations; ours 87 s per incident with qwen2.5:7b), handled by live progress and a pre-run demo incident.
- 01:15–02:00 Tue – **MCP server built (Phase 4 complete)** without the `mcp` package (a download was not approved): JSON-RPC 2.0 over stdio written on the protocol, 9 read-only tools, masked output, no approve tool. Orchestrator can call tools through it (`LOGPULSE_TOOLS=mcp`). Chat-agent routing eval added (`eval/chat_eval.py`); it found the rules router sent a made-up anomaly id to a tool, so the Critic now checks rules calls too. Evals/tests no longer write into the dashboard's activity feed.
- 01:00–01:15 Tue – **Simple view by default** (user: business / non-technical judges cannot evaluate too much data). Two levels: simple (plain words, 5 tabs, story of each incident; every sentence is built by code from tool facts, so the no-LLM-numbers rule still holds) and "Technical detail" (everything as before, 9 tabs). Plain names per system (e.g. OpenSSH = login server); High anomaly = "serious alert".
- 00:40–01:00 Tue – **UI redesign** (user asked for a better UI from the team's OpenPath repo). Kept Streamlit (low risk, all agent wiring unchanged); restyled with OpenPath's "Pulli" tokens: top bar + tabs instead of the sidebar, new Overview page (risk per system, busy systems, recent agent activity, one primary action), chat moved to its own "Ask LogPulse" tab, status as coloured words instead of emoji, flat boxes, Geist font (OFL). Design tokens reused, no OpenPath code copied (that repo has no licence file). Tests no longer write to `runs/incident_threads.jsonl`.
- 23:50 Mon–00:35 Tue – **Architecture v3 (Milestone 3)**, user authorised decisions without team approval ("make changes tomorrow if the team has a problem"). Rule: an agent only where the next step depends on what was found; fixed procedures run as code; an agent must prove its value with a number. Built: risk predictor (`detect/predict.py`), timeline + lagged links (`xai/`), incident graph with Correlation, Prediction, Advisor agents + Critic + human approval (LangGraph interrupt) + feedback memory (`agents/incident.py`), 12 runbooks + BM25, chat agent, model routing (`LLM_MODEL_REASONING=ollama:qwen2.5:7b`), Ollama health check. Agent downgrades now need a human (measured, §9). See `docs/ARCHITECTURE-V3.md`.
- 23:30 Mon – Night fixes (team approved the plan in `docs/PLAN-DAY2.md`): gate also checks claims (no "new event types"/"errors" when the facts say 0) in the main pipeline; Proxifier Drain3 masks host:port (one event had been split into two event types → D2 false positives 0.73 → 0.07); "new event type" = not seen in a training unit **automatically** when post-freeze templates occur inside training units (BGL, Proxifier: logs out of order vs the line-based freeze), else created after the freeze; Parser agent prompt has a worked example and gets its own errors back; demo: model kept loaded 30 min, warm-up, cached 10-log results. BGL High tier deferred to Prediction (probability tiers). Windows still 0.51: only 2M lines (hard rule 6 cap) → more data is the open option. qwen2.5:7b downloaded to D:\OllamaModels; default stays llama3.2 (7B also fails the layout and is slower).
- 16:45 Mon – Team asked for all 7 improvements. LLM on: **Ollama `llama3.2` (3B, local, already installed on D:)**, `LLM_MODEL=ollama:llama3.2` in `.env`; packages `langchain`, `langchain-ollama`; seed 42, output cap 512 tokens, 60 s client timeout. Gemini stays a one-line switch (`google_genai:<model>` + `GOOGLE_API_KEY`). Changes: (1) agents run on the LLM with rules fallback; (2) **investigation loop** (`agents/investigator.py`): the agent chooses which anomalies to open, calls compare_to_baseline / get_log_lines / get_explanation, proposes confirm / downgrade / escalate; the Critic re-checks every proposal against the same tool facts and rejects unsupported ones (e.g. "downgrade" with error lines); the gate applies accepted ones as triage; (3) HDFS/BGL severity = noisy-OR of each flagging detector's **validation precision**; (4) features = share **and log count** per event type (shares were diluted by one repeating event); (5) "new event type" = not seen in any **training unit** (train time boundary); (6) BGL units = **node × 30-min window** (node stored in `session_id`); (7) LLM names for the top 40 event types per dataset (`templates.name`, cached in `artifacts/<ds>/template_names.json`).
- 16:10 Mon – Milestones 1 + 2 built. Calibration choices (no architecture change): D3 robust z on **log** counts with limit max(3.5, train 99.5th pct) — raw-count z flagged 30% of OpenSSH train windows; D1 limit = validation 99.5th pct (0 for 5 of 6 datasets; BGL keeps producing new message types); sub-minute windows (10 s/30 s) only when 1-min windows give < 500 units (Windows). Critic rule: an optional detector flagging > 20% of units after training = drift → dropped and re-run (D1–D3 never cut; LightGBM kept with a caveat). Findings narrative goes to `analysis.json` beside `findings.json` (contract unchanged).
- 15:19 Mon – Phase 0 done. Added to Milestone 1: keyword tags per template (`templates.category`) and a thin Orchestrator → Parser agent run, so the Milestone 1 demo shows an agent. Parser agent refined: it proposes the header layout from 200 lines spread over the first chunk, but is **tested on the whole first chunk** (not on the 200 lines); failing lines go back to the LLM; accepted layout saved to `artifacts/<dataset>/layout.json` and reused, so reruns never call the LLM.
- 15:19 Mon – Teammate notebook `log_analysis_day1.ipynb` reviewed. It ran on the LogHub 2k samples it downloaded, with a regex fallback instead of Drain3. Reuse: its format table, level map, event keyword patterns, Proxifier/HealthApp numeric metrics, median/MAD baselines, chart ideas. Do not reuse: dropping duplicate lines (deletes bursts), sorting without line numbers (breaks evidence), no chronological split, label-based baselines, reading whole files into memory.
- 14:40 Mon – Locked v1.0 adopted as written, plus: Python 3.12 (not 3.11); chunk-level resume for parsing; durable agent resume via the LangGraph SQLite checkpointer; Docker compose (ui, pipeline+agents, MCP; healthchecks, restart policy) in Phase 5 only. LLM circuit breaker not adopted. Data: only the archives in `D:\data-bosch\BGSW`, so no download script and no LogHub 2k samples; parser accuracy proposal is in §5 (team to confirm).
- 14:25 Mon – Architecture LOCKED v1.0. LLM provider + key pending (supplied by the team at implementation). No fixed milestone times; phases run when the team asks. Single project; team split on request.
- 14:15 Mon – Final architecture: multi-agent only (not multimodal). Agents by job (Bosch names); one system bundle per dataset. All 6 system types: HDFS_v1, BGL (labelled), Windows slice, HealthApp, OpenSSH, Proxifier (unlabelled). Parquet + DuckDB for data, SQLite for agent state. LangGraph + langchain-core; MCP on Day 2. SHAP + counterfactual on Day 1; Granger/PCMCI on Day 2. Supervised LightGBM on the labelled sets.
- 13:25 Mon – Agentic design: LLM orchestrator with plan check; Parser, Log Analysis, Critic agents; code gate; rules fallback; agent trace + replayable run manifest.
- 13:00 Mon – Drain3 learn → freeze → match with a message cache; LLM-per-line classification rejected (slow, non-deterministic, no notion of normal).
- 12:40 Mon – Bosch gave LogHub + AIT repo as data sources.

## 11. Day 1 demo script (≤90 s)
1. Dataset picker → profile: lines, time span, components, levels, event types, parser accuracy.
2. Timeline: volume, error rate, top event types per window; anomaly markers.
3. Click the top anomaly → detectors fired, score, SHAP bars, counterfactual; evidence drawer with raw lines.
4. Early signals: flags before a labelled failure burst on BGL, with lead time.
5. Findings from the Log Analysis agent, approved by the Critic; click an evidence ID → raw lines. Toggle "no LLM" → same facts from rules.
6. Evaluation panel: P/R/F1 on HDFS/BGL; injected-anomaly detection rate on the other 4 (marked synthetic).

## 12. Presentation brief
Prompt to paste with this file:
> Using ONLY the facts in this file, create a 10–12 slide deck for a ≤5-minute pitch to Bosch engineers. One idea per slide, ≤5 bullets, ≤10 words per bullet, 2–3 sentences of speaker notes each. Numbers only from §9; show "TBD" otherwise. Turn the §4 diagram into the architecture slide. Engineering tone, no hype.

Slides: title + pitch (§1) · problem (§2) · how it works (§3) · architecture (§4) · datasets (§5) · AI vs code (§7) · demo (§11) · results (§9) · honest limits (§7) · plan (§8).
