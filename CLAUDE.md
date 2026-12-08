# CLAUDE.md – LogPulse

You are helping a team at the Bosch BGSW AI Hackathon (7–8 Dec 2026).
**Read `docs/PROJECT-CONTEXT.md` first.** It is the source of truth: problem, architecture, datasets, evaluation rules, plan.
If this file and PROJECT-CONTEXT.md disagree, stop and ask.
**Architecture LOCKED v1.0 (14:25 Mon).** Do not redesign. Propose changes; the team decides.
**v4 adopted Tue 8 Dec 10:30** (merged with the second team repo): `docs/ARCHITECTURE-V4.md` is the target. Build it in the order of its §6 and keep the old path working behind a flag. `docs/WALKTHROUGH.md` shows today's system on real logs.

## How to work with us
- We go **step by step**. Work only on the current phase (see "Phases"). When its "Done when" list is met, stop, summarise what you built, and wait.
- Keep code simple and readable. The team must be able to explain every line to judges. Prefer plain pandas/DuckDB/scikit-learn over clever abstractions.
- After each step, tell us in 3–5 lines: what you built, how to run it, and what it printed (real numbers).
- Ask before adding a dependency or changing a contract in `logpulse/common/`.

## What we are building (short)
Multi-agent log intelligence (**not multimodal**). Principle: **agents decide, tools compute, code gates.**
- **Agents (horizontal, LangGraph):** Orchestrator, Parser, Log Analysis, Critic (Day 1); Correlation, Prediction, Advisor (Day 2).
- **System bundles (vertical):** one per dataset in `artifacts/<dataset>/`, holding the adapter config, frozen Drain3 state, baseline, thresholds and trained models. Every tool takes `dataset=` and loads only that bundle. Never pool datasets.
- **Datasets:** `hdfs`, `bgl` (labelled) · `windows`, `healthapp`, `openssh`, `proxifier` (unlabelled).

Pipeline per dataset:
`raw file → adapter (split header/message) → Drain3 templates → events.parquet → chunk (session or time window) → count table → baseline + detectors (+ LightGBM if labelled) → anomalies + evidence + SHAP + counterfactual → agents → findings`

## Repo layout
```
logpulse/
  common/     schema.py (Pydantic + table columns), config.py (paths, seeds), ids.py (stable hashes)
  ingest/     adapters/{hdfs,bgl,windows,healthapp,openssh,proxifier}.py, parser.py, store.py, profile.py
  detect/     features.py, d1_new_event.py, d2_count_distance.py, d3_spike.py, d4_ngram.py,
              d5_iforest.py, supervised.py, registry.py, run.py
  xai/        shap_explain.py, counterfactual.py, (Day 2) causal.py
  agents/     llm.py, state.py, tools.py, orchestrator.py, parser_agent.py, log_analysis.py,
              critic.py, gate.py, validator.py, graph.py
  mcp/        server.py (Day 2)
  ui/         app.py
  eval/       splits.py, evaluator.py, inject.py, parser_accuracy.py, rerun_diff.py
  cli.py      python -m logpulse.cli <command> --dataset <name>
data/raw/<dataset>/         raw downloads           (gitignored; on D:\)
data/processed/<dataset>/   parquet outputs         (gitignored)
artifacts/<dataset>/        drain3 state, thresholds, models, run manifests (gitignored)
runs/                       agent traces (JSONL), SQLite checkpointer
docs/PROJECT-CONTEXT.md
```

## Data contracts (in `logpulse/common/schema.py`; frozen in Phase 0)
`data/processed/<dataset>/`
- `events.parquet`: line_no, ts, component, level, template_id, session_id (nullable), label (nullable: 0/1), file
- `templates.parquet`: template_id, text, count, first_seen, name (nullable), category (nullable), named_by (llm|rules|none)
- `units.parquet`: unit_id, unit_type (session|window), start, end, n_lines, n_error, n_warn, n_new_templates, label (nullable), split (train|val|test)
- `counts.parquet`: unit_id × template_id counts (wide)
- `anomalies.parquet`: anomaly_id, unit_id, start, end, detectors (list), score, severity (High|Medium|Low), reason, evidence_ids (list)
- `evidence.parquet`: evidence_id, kind (log_lines|template|window_stats|shap|counterfactual), ref (file + line range or query), summary
- `profile.json`, `findings.json` (dataset_profile, top_anomalies, early_signals, affected_components, evaluation, generated_by)

Tools return an `AnomalyReport` (Pydantic): anomaly + evidence + shap_top_k + counterfactual. Day 2 adds causal + prediction.

## Hard rules
1. **The LLM never produces a number.** Every number in agent output must exist in the facts JSON; `agents/validator.py` enforces this.
2. **Deterministic:** fixed Drain3 config, `random_state=42`, thresholds chosen on validation then frozen, `anomaly_id = hash(dataset, unit_id, start, end, detectors)`. Rerun must diff to zero.
3. **Chronological split** 60/20/20 per dataset. Never tune on test. Report precision, recall, F1, MCC; never accuracy alone.
4. Unlabelled datasets: results come from **injected synthetic anomalies** (and OpenSSH rule pseudo-labels). Always mark them as such in code output and UI.
5. **Stream big files** in chunks (100k–500k lines). Time the first 500k lines, print the projection; if over 20 min, slice by time and log it in `profile.json`.
6. **Windows:** read the archive as a stream and stop at `max_lines` (default 2,000,000). Never extract the whole file.
7. **Single writer:** only the pipeline writes Parquet. Agents and UI open DuckDB read-only.
8. Mask IPs and hostnames before sending text to a hosted LLM. Keys in `.env` (gitignored). Every LLM call has a timeout and a rules fallback.
9. Windows 11 laptop, 16 GB RAM: use `pathlib`; no hard-coded `/` paths; keep raw data on D:.
10. AIT repo is GPL-3.0: re-implement ideas, never copy code.
11. Causal edges (Day 2) are "A precedes and predicts B". Never write "proves" or "causes" in UI text.
12. Real results go into PROJECT-CONTEXT §9 with how they were measured.

## Phases
Mark `[x]` as items finish. **Current phase: Phase 5 + v4 build steps (docs/ARCHITECTURE-V4.md §6). Milestone 3 (Phases 3 + 4, incl. MCP) built Tue night — see docs/ARCHITECTURE-V3.md.**

### Phase 0 – Setup 
- [x] Repo skeleton as above; Python 3.12 venv on D:; `requirements.txt` (pandas, pyarrow, duckdb, drain3, scikit-learn, lightgbm, shap, langgraph, langgraph-checkpoint-sqlite, langchain-core, streamlit, plotly, pydantic, python-dotenv); `.env.example`; `.gitignore`
- [x] `common/config.py` (raw archives from env var `LOGPULSE_RAW`, default `D:\data-bosch\BGSW`; outputs under the repo's `data/` and `artifacts/`), `common/schema.py`, `common/ids.py`
- [x] No download script: `ingest/archive.py` streams lines out of the BGSW archives in place (.zip / .tar.gz), never extracts to disk
- [x] `cli.py` skeleton with `profile`, `parse`, `detect`, `evaluate`, `analyse` commands
**Done when:** `python -m logpulse.cli parse --dataset proxifier --sample` parses the first 2,000 lines of `Proxifier.log` and prints the template count.

### Phase 1 – Milestone 1: Setup & Exploration 
- [x] Adapters for all 6: header regex → ts, component, level, message (+ session_id for HDFS, label for HDFS/BGL)
- [x] Drain3 learn on the train period → freeze → match the rest; cache masked message → template_id
- [x] `events.parquet`, `templates.parquet` per dataset, written as numbered chunk parts + a `_done` marker; a rerun skips finished parts (chunk-level resume)
- [x] `profile.json` per dataset: lines, time span, components, levels, template count, label ratio, unparsed rate, parse time
- [x] Chunking → `units.parquet`, `counts.parquet`; window size chosen so each split has enough units (print the counts)
- [x] Baseline metrics per unit: volume, error/warn rate, new templates
- [x] Keyword tags per template → `templates.category` (error, security, timeout, restart, warning, performance, other; first match wins; `named_by: rules`). Team decision 15:19
- [x] Thin agent run (team decision 15:19): LangGraph Orchestrator (default plan) → Parser agent (see `docs/PARSER-AGENT.md`: propose on 200 sampled lines, test on the whole first chunk, ≤3 tries, built-in adapter fallback, `layout.json` reused on reruns) → ingest tools. SQLite checkpointer, trace to `runs/*.jsonl`. Must run with no LLM key
- [x] Parser accuracy (grouping + parsing accuracy) on HDFS vs `HDFS.log_templates.csv` (GA 0.7847, PA 0.785); template count + new-after-freeze for the other 5 in `parse_stats.json` (growth curve not built)
- [x] UI page: dataset picker, profile table, timeline (volume, error rate, top event types)
**Done when:** for every dataset we can show format, fields, components, time range, labels, event types and trends, with real numbers in §9.

### Phase 2 – Milestone 2: Anomaly Detection + Log Analysis Agent 
- [x] D1 new event type, D2 count-vector distance, D3 robust z-score spike (Must)
- [x] D5 IsolationForest + SHAP; counterfactual (Should); LightGBM on HDFS/BGL (Should); D4 n-gram (Could) — D4 cut
- [x] Vote → severity (≥2 detectors or an error spike = High)
- [x] Evidence: each anomaly → raw log lines (file + line numbers), top templates, unit vs baseline
- [x] Evaluator: P/R/F1/MCC on HDFS/BGL test split; injected-anomaly detection rate on the other 4
- [x] Agents in LangGraph: Orchestrator → Parser → Log Analysis → Critic (loop ≤2) → Code gate → findings; rules fallback; trace to `runs/*.jsonl`; SQLite checkpointer so a rerun with the same `thread_id` resumes from the last finished step
- [x] UI: anomaly table, evidence drawer, SHAP bars, evaluation panel, agent trace
**Done when:** the Day 1 demo script (PROJECT-CONTEXT §11) runs live end to end.

## Day 2 starts here. Only begin when the team says "go to Day 2".
Before starting: re-read PROJECT-CONTEXT §0, §9 and §10 (what actually works and what was cut on Day 1) and fix any Day 1 Must item that is still broken first.

### Phase 3 – Milestone 3a: Correlation + Prediction agents 
- [x] Event timeline per dataset: anomalies + top event types ordered in time (`xai/timeline.py`)
- [x] Causal tool (`xai/causal.py`) — Granger + follow-rate lift on pairs the agent picks; root-cause ranking not built: Granger tests between frequent event types (≥20 occurrences) per dataset; PCMCI (tigramite) if time allows; output edges (cause, effect, lag, strength, method) + root-cause candidates (out-degree weighted by how early the event appears)
- [x] **Correlation agent** (ReAct): picks which anomalies to link, calls the timeline + causal tools, writes the event chain with evidence IDs. Rule: a link needs time order + shared component + a significant lagged test
- [x] Prediction tool (`detect/predict.py`) — built as system-wide 10-min slots, recency table vs LightGBM chosen on validation (per-window framing failed, §9): LightGBM on window features at time t → label "anomaly in the next N windows" (HDFS: next sessions; BGL: next windows), horizon picked from {15, 30, 60} min; SHAP on top; lead time = minutes between first warning and labelled burst
- [x] Unlabelled datasets: risk score = trend of the anomaly score + precursor event types seen before past flags (marked "unsupervised risk")
- [x] **Prediction agent** (tool use): picks the horizon, calls the tool, explains the risk; High/Medium/Low from probability thresholds chosen on validation
- [x] Both agents' output goes through the Critic and the code gate
- [x] UI: causal graph view, risk per dataset, lead-time numbers
**Done when:** BGL and HDFS each show an event chain, a risk score with lead time, and the metrics beside them; the 4 unlabelled datasets show an unsupervised risk score (marked as such).

### Phase 4 – Milestone 3b: Advisor agent + MCP 
- [x] `knowledge/runbooks/*.md`: one file per pattern we actually found (e.g. SSH brute force, BGL hardware/kernel errors, HDFS block failures), each with actions, expected impact, confidence notes
- [x] BM25 runbook search tool; withhold the answer when the evidence is weak
- [x] **Advisor agent** (ReAct + RAG): answers "Why is X happening?", "What should I do?", "Which system is most at risk?" using read tools + runbooks; returns actions with confidence + expected impact + evidence IDs
- [x] LangGraph `interrupt`: actions are proposals and wait for human approval in the UI; nothing executes
- [x] MCP server (`mcp/server.py`, stdio JSON-RPC written on the protocol, no extra package; Orchestrator uses it with LOGPULSE_TOOLS=mcp) exposing the same tools (`profile`, `detect`, `get_evidence`, `explain`, `causal_graph`, `predict`, `search_runbooks`), each taking `dataset`; agents switch to calling it
- [x] UI: chat panel (chat agent picks tools) ; approve/reject buttons for actions
**Done when:** a typed question gets a grounded answer with clickable evidence IDs, and proposed actions wait for approval.

### Phase 5 – End-to-end demo + pitch 
- [ ] One dashboard flow: overview (risk per dataset) → incident view (evidence, SHAP, counterfactual, causal chain, prediction, actions) → chat
- [ ] Rerun-diff = 0 (done 8 Dec: all 6 systems, `eval/rerun_diff.py`); "LLM off" parity (done: `eval/team_eval.py`); demo rehearsed twice on a clean run (team)
- [ ] PROJECT-CONTEXT §9 filled with real numbers; §0 says what is live vs simulated
- [ ] 5-min pitch from PROJECT-CONTEXT §12
- [x] Docker compose: built as one `logpulse` container (API + built website + read tools), healthcheck + `restart: unless-stopped`; data/artifacts mounted read-only from D:, `runs/` in a named volume. Pipeline and MCP stay host commands
- [x] v4 step 1: SHAP + counterfactual in the incident view (website Evidence graph + Live run pages, `xai/explain.py`); `validator.check_facts` at every gate also checks ids, IPs, dates, times; gate also checks ids, IPs, times, "caused" wording and that each number keeps its label (the walkthrough found two wrong sentences that passed)
- [ ] v4 step 2: HDFS early warning from the first 60 s of a block, used by `predict` (HDFS lead time)
- [x] v4 step 3: root-cause ranking in the event chain (`xai/rootcause.py`, Evidence graph page)
- [ ] v4 step 4: live agent progress in the UI (event bus)
- [x] v4 step 5 (chat): team chat `agents/team.py` – supervisor, 4 specialists in parallel (`Send`), code review round, chat memory, "Ask about this alert", approvals in chat, label check in the writer. Not built: `search_logs`, the incident page still uses the v3 incident graph. Second UI (React `web/` + `logpulse/api/web.py`) with a Milestone 3 page; team picks A or B (ARCHITECTURE-V4 §10)
- [x] v4 step 6: eval categories: trick questions, no-future, memory follow-ups, LLM-off parity (`eval/team_eval.py`, artifacts/team_eval_*.json)
**Done when:** "show the end-to-end working solution that correlates, predicts and recommends with clear evidence" can be answered live.

## LLM access
LangChain/LangGraph do not include an LLM. `agents/llm.py` is the only place that creates the model:
`init_chat_model(os.environ["LLM_MODEL"])`, e.g. `LLM_MODEL=anthropic:<model>` or `openai:<model>` or `google_genai:<model>` or `ollama:<model>`,
with the matching provider package installed and its key in `.env` (`ANTHROPIC_API_KEY`, `OPENAI_API_KEY`, `GOOGLE_API_KEY`).
Every call: timeout, retry once, then the rules fallback. Log the model name in each run manifest.
**Provider (Tue): local Ollama, no key: `LLM_MODEL=ollama:llama3.2` (fast steps), `LLM_MODEL_REASONING=ollama:qwen2.5:7b` (agents).** Rules that still hold:
- never ask for, invent or hard-code a key; put placeholders in `.env.example` only (`LLM_MODEL=`, `ANTHROPIC_API_KEY=`, `OPENAI_API_KEY=`, `GOOGLE_API_KEY=`)
- `get_llm()` returns `None` when `LLM_MODEL` is unset, and every agent must still run on its rules path / default plan
- when the team gives the provider: install its package, fill `.env`, run one tool-calling smoke test, then continue

## Team split
Single project for now. Split into roles only when the team asks.
