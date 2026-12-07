# LogPulse workflow: orchestrator + 3 Day-1 agents

Principle: **agents decide, tools compute, code gates.** Times are rough estimates for BGL (4.7M lines), to be replaced by measured values in PROJECT-CONTEXT.md §8.

## 1. Whole run at a glance
```text
 Goal: "analyse BGL"  (dashboard button or CLI)
   │
 ┌─▼──────────────────────────── ORCHESTRATOR AGENT ────────────────────────────┐
 │ 1 read agent registry  2 LLM drafts plan  3 code checks plan order           │
 │ 4 run each step, watch status  5 replan on failure (max 2)  6 assemble report │
 └─┬────────────────────────────────────────────────────────────────────────────┘
   │ step 1
 ┌─▼── PARSER AGENT (ReAct) ───────────────────────────────┐   ~10–15 min
 │ sample 20 lines → LLM proposes layout → test on 10k     │
 │ (≥99% parsed? else feedback, retry ≤3)                  │
 │ → Drain3 learn / freeze / match → Parquet               │
 │ → LLM names templates (batches of 20) → code checks     │
 └─┬───────────────────────────────────────────────────────┘
   │ step 2
 ┌─▼── LOG ANALYSIS AGENT (ReAct) ─────────────────────────┐   ~5–8 min
 │ A strategy: profile → LLM picks ≤4 configs from registry│
 │             → code scores each on validation → keep best│
 │ B detect:   run detector tools D1–D5 → vote → severity  │
 │             → evaluator (precision/recall/F1 vs labels) │
 │ C investigate top-K: LLM chooses evidence tools         │
 │             → groups anomalies into incidents → lead time│
 │ D draft findings with evidence IDs                      │
 └─┬───────────────────────────────────────────────────────┘
   │ step 3
 ┌─▼── CRITIC AGENT (reflection) ──────────────────────────┐   ~1–2 min
 │ re-fetch every evidence ID, recompute every number      │
 │ verdict per finding → revise (≤2 rounds) or withhold    │
 └─┬───────────────────────────────────────────────────────┘
   │ step 4
 ┌─▼── CODE GATE ───────────────────────────────────────────┐
 │ every number + ID exists, severity matches code?         │
 │ pass → report     fail → rules summary for that finding  │
 └─┬───────────────────────────────────────────────────────┘
   ▼
 Findings report + dashboard + agent trace → human feedback (confirm / false positive) → memory
```

## 2. Shared state (LangGraph `RunState`, checkpointed in SQLite; same thread_id resumes)
| Field | Written by | Content |
|---|---|---|
| `goal`, `dataset`, `run_id` | Orchestrator | what to do, on which data |
| `plan`, `plan_round` | Orchestrator | ordered steps, replan count |
| `layout`, `parse_stats` | Parser | field layout, parse rate, lines, templates, time |
| `profile` | Log Analysis | fields available, time span, label type, volume |
| `strategy` | Log Analysis | grouping, window size, detectors, thresholds, validation score |
| `anomaly_ref` | Log Analysis | pointer to the anomaly rows in anomalies.parquet (rows stay out of the state) |
| `metrics` | Evaluator tool | precision, recall, F1, MCC, false alarms/day, lead time |
| `findings` | Log Analysis | draft findings with evidence IDs |
| `critique`, `revision_round` | Critic | verdict per finding, rounds used |
| `gate_result`, `report_path` | Code gate | pass/fail per finding, report location |
| `trace` | every agent | step, agent, reasoning summary, tool, args, result digest, ms (also JSONL) |

## 3. Orchestrator agent (plan-and-execute supervisor)
1. **Receive goal**: `{"goal": "analyse", "dataset": "BGL", "path": "data/raw/BGL/BGL.log"}`.
2. **Read the agent registry**: each agent's name, inputs, outputs, preconditions.
3. **LLM drafts the plan**, e.g. `[parse, analyse, critique, gate, report]`; it may add optional steps the goal asks for (e.g. `compare_llm_baseline`).
4. **Code checks the plan** against the dependency graph (parse → analyse → critique → gate → report). Invalid → LLM fixes it (max 2) → else the default plan.
5. **Execute** step by step; after each step read its status. On failure the LLM picks one bounded option: *retry with a change*, *skip an optional step*, or *stop with a report of what worked*. Max 2 replans.
6. **Assemble** the report and optionally pause (LangGraph `interrupt`) for human feedback.
Day 2: also routes typed questions to the Correlation, Prediction or Advisor agent.

## 4. Parser agent (ReAct)
| # | Action | Who | Gate / output |
|---|---|---|---|
| 1 | `sample_lines`: 20 lines from start, middle, end of the file | tool | raw samples |
| 2 | Propose the header layout using a fixed field vocabulary: `label, unix_ts, date, time, datetime, node, component, level, pid, session_id, content, ignore` | LLM | layout JSON |
| 3 | `test_layout` on 10k random lines | tool | parse rate + failing examples |
| 4 | If parse rate < 99%: read failures, revise layout (max 3 tries); still failing → known LogHub layout if the dataset is known, else report failure to the orchestrator | LLM → tool | layout accepted |
| 5 | `run_parser`: stream 500k-line chunks → split header → mask values → Drain3 **learn** on the training period → **freeze** → **match** the rest (cache: masked message → template ID) → write numbered Parquet parts (rerun skips finished parts) | tool | lines, parse rate, templates, new templates, seconds |
| 6 | Check the template-growth curve; too many templates → warn the orchestrator | tool | ok / warning |
| 7 | `name_templates` in batches of 20: event name, category (memory, disk, network, hardware, auth, app-error, lifecycle, other), variable names | LLM | names |
| 8 | Check names: variable count = number of `<*>`, category from the fixed list; failures stay unnamed | code | `templates` table updated |

## 5. Log Analysis agent (ReAct + tools), Bosch Milestone 2
**A. Choose a strategy**
1. `profile_dataset`: which fields exist (session ID? node? timestamps?), label type, time span, lines per minute.
2. LLM picks ≤4 candidate configs **from the registry**, e.g. BGL: window per node vs global, 5 vs 15 min, detectors D1 D2 D3 D5 (D4 needs sessions). HDFS: sessions by block ID, D1 D2 D4 D5.
3. `score_on_validation` for each candidate (code): F1 on the validation slice when labels exist; for unlabelled data, alerts/day within budget + detector agreement.
4. Keep the best; store the choice and all scores in the run manifest.

**B. Detect**
5. `run_detector` with the chosen config on the test period → anomaly rows with detectors fired, vote, severity (all code).
6. `evaluate` (if labels): precision, recall, F1, MCC, false alarms/day, PR-AUC.

**C. Investigate**
7. `get_anomalies(top_k=15)` by severity and score.
8. Per anomaly the LLM chooses tools (max 8 calls): `get_window_stats`, `compare_to_baseline`, `get_template_history`, `get_raw_lines` (≤20 lines), `read_memory`.
9. LLM proposes incident groups (same node, adjacent windows, shared template); code accepts a group only if those overlap rules hold.
10. `lead_time` (code): for incidents before a labelled failure (or a FATAL burst when unlabelled), minutes of warning.

**D. Draft findings**
11. Findings JSON under Bosch's three checkpoint questions (*how we explored*, *key patterns*, *early signals*):
```json
{"finding_id": "F-03", "type": "early_signal", "severity": "High",
 "claim": "Node R02-M1 logged new template T88 at 14:05; hardware events rose to 9x baseline before the 14:40 failure (lead time 35 min).",
 "evidence_ids": ["E-212", "E-213", "E-219"], "numbers_used": ["14:05", "9x", "14:40", "35"]}
```
(Illustrative values, not results.)

## 6. Critic agent (reflection / LLM-as-judge)
1. For each finding: `get_evidence` re-fetches every ID; `recompute_stat` recomputes every number the claim uses.
2. Verdict: **supported**, **overstated**, **unsupported** or **missing context**, with a reason.
3. Anything not supported → revision list back to the Log Analysis agent (round ≤2), which revises or drops the finding.
4. After 2 rounds, still-unsupported findings are **withheld** and listed as such in the report.

## 7. Code gate, report, feedback
- Gate: extract every number and ID from the text; each must exist in the evidence store; severity must equal the code-computed severity. Fail → that finding is replaced by a rules-generated sentence.
- Report: `findings.json`, a markdown report, dashboard panels (overview, timeline, anomalies, evidence drawer, evaluation, agent trace).
- Feedback: user marks findings *confirmed* or *false positive* → `memory` table → next run's Log Analysis agent down-ranks known-benign patterns with the reason shown. Scores are always computed with memory off.

## 8. Failure paths
| What goes wrong | What happens |
|---|---|
| LLM unavailable or times out | Orchestrator runs the default plan; Parser uses the known layout; Log Analysis uses the default config; rules summary instead of findings |
| Layout parse rate < 99% after 3 tries | Known LogHub layout, else stop with a clear error and partial profile |
| Projected parse time > 20 min | Orchestrator replans to a time slice (first N days), stated in the report |
| Too many anomalies (alert flood) | Strategy step rejects configs above the alerts/day budget |
| Critic rejects a finding twice | Finding withheld and listed |
| Gate fails | Rules sentence for that finding |
| Agent exceeds max steps | Loop stops, best result so far + note in the trace |
