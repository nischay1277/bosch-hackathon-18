# LogPulse v4 – one system from both team repos (adopted, Tue 8 Dec)

Status: **adopted Tue 8 Dec 10:30** (user decision). **Built Tue 12:30: the team chat** (§9); other steps open. Base = our repo (`bosch-hackathon-18`). Ideas from the second repo
(`pavithra2870/LogPulse`) are **re-implemented in our code**, not copied in as a second app.
Legend: **have** = built and measured in our repo · **build** = still to do · origin = ours / theirs.

## 1. Stack: Streamlit + Ollama vs React + FastAPI + Groq

| | Streamlit + Ollama (ours) | React + FastAPI + Groq (theirs) |
|---|---|---|
| Where logs go | stay on the laptop | sent to a hosted model (no IP masking found in their code) |
| Keys / limits | none | Groq keys; free daily limits (their code rotates keys) |
| Speed | qwen2.5:7b ~50–75 s per incident, llama3.2 ~20–45 s, rules ~2 s | ~7 s for 11 investigations |
| UI | all Python, simple + technical views, AppTest smoke tests | custom pages, live streaming |
| Team can explain every line | yes | needs JS + API knowledge |

**Decision: Streamlit + Ollama.** The only real difference is speed, and we fix that without a hosted model:
show each agent's progress live (event bus, §2 item 7), pre-run the demo incident, and use llama3.2 for single
quick steps. A hosted model stays possible later through `LLM_MODEL` (masking is already applied), but it needs a
new package and keys, so it is a team decision and not needed for the demo.

## 2. What we take from each repo

**Keep from ours (have):** 6 system bundles (all six BGSW archives) · Parser agent + frozen Drain3 · detectors
D1/D2/D3/D5 + LightGBM · SHAP + counterfactual · evidence store · timeline + lagged-link tool (Granger + follow-rate)
· BGL risk forecast + unsupervised risk for the 4 unlabelled systems · BM25 runbooks that withhold on weak evidence ·
Critic + number gate · LangGraph `interrupt` approval + feedback memory · Autopilot replay (no peeking, grouping,
budget) · MCP server (9 tools) · IP/host masking · deterministic ids + rerun diff · 21 tests + 4 eval scripts.

**Adopt from theirs (build, re-implemented):**

| # | Idea | Where it goes | Why | Effort |
|---|---|---|---|---|
| 1 | Early warning from the first 60 s of an HDFS block | `detect/early.py`, called by `predict` for hdfs | gives HDFS a lead time (time-to-failure stretch); we have none on HDFS | 60–90 min |
| 2 | One supervisor, two triggers (alert or question), specialists fan out with LangGraph `Send`, one review round, a writer | `agents/team.py`; old chat/incident entry points kept behind a flag | one graph for chat and incidents; parallel where steps don't depend on each other | 90 min |
| 3 | Chat memory per thread | SQLite checkpointer in the chat graph | follow-ups like "and what should I do about it?" | 30 min |
| 4 | Gate also checks ids, IPs, times, paths and bans "caused by" | `agents/validator.py` | catches wrong entities, not only wrong numbers | 20 min |
| 5 | `find_common_factors` (what affected units share: component, host, path) and `find_similar_past` (past incidents + human decisions) | `agents/analysis_tools.py`, MCP | richer correlation; uses our feedback memory | 45 min |
| 6 | `estimate_impact` (units, components, lines touched, from facts) | Advisor tools | "expected impact" in recommendations comes from data | 20 min |
| 7 | Agent event bus: "working / done" per agent | `agents/bus.py` + `st.status` in the UI | judges see agents work live; hides model latency | 45 min |
| 8 | `search_logs` (word, id or masked IP in a time range, read-only DuckDB) | tool + MCP | better free-text questions | 30 min |
| 9 | Eval categories: trick questions, no-future, memory follow-ups, LLM-off parity, evidence coverage | `eval/chat_eval.py`, `eval/incident_eval.py` | stronger honesty story | 45 min |
| 10 | Chatbot inside the incident view: "Ask about this alert" passes the alert id to the chat agent | `ui/app.py` incident page | Phase 5 asks for overview → incident → chat as one flow | 20 min |
| 11 | Meaning check (their LLM-judge idea, done in code): a number must keep the label it has in the facts, and "above threshold" must be true | `agents/validator.py` | the walkthrough found two sentences with real numbers but wrong meaning that passed the gate | 30 min |

**Not taken:** OpenStack (not in the BGSW archive), Groq key rotation, the React app (its page ideas – Live,
Team – move into Streamlit).

## 3. Architecture

```mermaid
flowchart TD
  subgraph DATA["Data plane (code, one bundle per system, 6 systems)"]
    RAW["Raw logs (6 BGSW archives, streamed)"] --> PA["Parser agent + frozen Drain3"]
    PA --> TAB["events / units / counts (Parquet)"]
    TAB --> DET["Detectors D1 D2 D3 D5 + LightGBM"]
    DET --> XAI["Evidence: log lines, SHAP, counterfactual"]
    TAB --> RISK["Risk: BGL forecast, HDFS early warning (new), unsupervised risk"]
  end
  DET --> TRIG{"Trigger"}
  AUTO["Autopilot replay (as_of time, no peeking)"] --> TRIG
  USER["Person asks a question"] --> TRIG
  TRIG -->|alert| SUP["Supervisor (Orchestrator)"]
  TRIG -->|question| SUP
  SUP -->|"alert: fixed plan by code / question: LLM picks, rules fallback"| W1
  subgraph W1["Specialists (Send, parallel where independent)"]
    LA["Log Analysis"]
    CO["Correlation"]
  end
  W1 --> PR["Prediction (uses accepted links)"]
  PR --> ROUTE{"High or escalated?"}
  ROUTE -->|yes| AD["Advisor (runbooks + impact)"]
  ROUTE -->|no| KEEP["Keep watching"]
  AD --> CR["Critic (reflection, max 2 rounds)"]
  KEEP --> CR
  CR --> REV{"Supervisor review: question fully answered?"}
  REV -->|"no, once"| W1
  REV -->|yes| GATE["Code gate: numbers, ids, IPs, times, wording"]
  GATE --> WR["Writer: short answer + evidence ids"]
  WR --> HUM{"Human approval (LangGraph interrupt)"}
  HUM -->|approve / reject| MEM["Feedback memory -> find_similar_past"]
  WR --> UI["Streamlit: Overview -> Incident -> Ask -> Autopilot"]
  TOOLS["Tool registry: profile, detect, evidence, explain, timeline, causal, predict, runbooks, common factors, similar past, impact, search_logs"] -.-> W1
  TOOLS -.-> MCP["MCP server (stdio)"]
  LLM["llm.py: Ollama qwen2.5:7b reasoning, llama3.2 fast, rules fallback, masking"] -.-> SUP
```

## 4. Runtime workflow

**Alert path (Autopilot or a High anomaly)**
1. Detectors flag a unit; code groups it with an open incident at the same place within 60 min, or opens a new one.
2. Supervisor runs the fixed plan (code): Log Analysis and Correlation in parallel.
3. Log Analysis: confirm / downgrade / escalate with SHAP and counterfactual. Correlation: lagged links (Granger +
   follow-rate), common factors, similar past incidents. Critic keeps a link only if the cause came first, p < 0.01, lift >= 1.5.
4. Prediction: risk band (High/Medium/Low from validation thresholds), lead time, what to watch next (only from accepted links).
5. Route (code): Advisor only if High or escalated. Advisor: runbook actions with confidence, expected impact from
   `estimate_impact`, evidence ids; withholds when evidence is weak.
6. Critic, then the code gate (numbers, ids, IPs, times, "precedes and predicts" wording). Writer makes the short story.
7. Actions wait in the approval inbox (`interrupt`). Decisions go to feedback memory and come back through `find_similar_past`.

**Question path (Ask LogPulse)**
1. Supervisor reads the question and the thread memory; the LLM picks the specialists (rules router if no LLM).
2. Specialists run (parallel), each with its own tools and at most 3 rounds.
3. Supervisor review: if part of the question is unanswered, ask one more specialist (once).
4. Gate and writer as above; answer of at most 3 sentences with clickable evidence ids.

Every tool takes `dataset=` and `as_of=`; no tool sees logs after `as_of`. The LLM never produces a number.

## 5. What is left until the end of Day 2

| Item | Type | Status |
|---|---|---|
| Correlation + Prediction agents, H/M/L risk, recommendations, Advisor Q&A, MCP, approval | M3 / M4 | have |
| SHAP + counterfactual inside the incident view (now only on the technical Anomalies page) | Phase 5 must | build, 30 min |
| Rerun diff = 0 on Day 2 outputs | Phase 5 must | build (run `eval/rerun_diff.py`) |
| LLM-off demo + two clean rehearsals | Phase 5 must | build |
| §9 complete, §0 live vs simulated, 5-min pitch | Phase 5 must | build |
| Time-to-failure: BGL median lead 50 min | stretch | have |
| Time-to-failure on HDFS | stretch | build (item 1) |
| Root cause with an evidence graph: chain graph exists, ranking missing | stretch | build: rank chain events by out-degree × earliness, 45 min |
| NL queries (21/22 routed) and LangGraph | stretch | have |
| Chat follow-up memory | gap | build (item 3) |
| Chatbot inside the incident flow ("Ask about this alert") | Phase 5 must (overview → incident → chat) | build (item 10) |
| Gate checks that each number keeps its meaning | gap found by the walkthrough | build (item 11) |
| Live agent progress in UI | gap | build (item 7) |
| Docker compose | optional | only if everything else is done |

## 6. Build order after the Milestone 3 presentation

Order = demo impact first; every step keeps the old path working (flag) so the demo never breaks.

| Step | Work | Time | Done when |
|---|---|---|---|
| 0 | Freeze, pre-run the demo incident, rehearse M3 | until 12:00 | M3 presented |
| 1 | SHAP + counterfactual in the incident view; gate entity + meaning checks (#4, #11) | 70 min | AppTest shows them; the walkthrough's two wrong sentences are blocked; tests pass |
| 2 | HDFS early warning (#1) – owners of the second repo know this model | 90 min | P/R/F1 + lead time on the HDFS test split in §9 |
| 3 | Root-cause ranking in the chain | 45 min | top cause shown with its evidence ids |
| 4 | Event bus + live agent progress (#7) | 45 min | each agent shows working/done while it runs |
| 5 | Supervisor graph with `Send`, review round, chat memory, "Ask about this alert" (#2, #3, #10), tools #5 #6 #8 | 2 h | chat_eval and incident_eval no worse than today; old path behind a flag |
| 6 | New eval categories (#9) | 45 min | numbers in §9 |
| 7 | Rerun diff, LLM-off check, §9/§0, pitch, two rehearsals | last 90 min | Day 2 checkpoint answered live |

Steps 2 and 6 can run in parallel with 1, 3 and 4 (different files). Step 5 touches the agents, so one person.

## 7. Rules that do not change
Agents decide, tools compute, code gates · the LLM never produces a number · chronological splits, thresholds
frozen on validation · "A precedes and predicts B", never "causes" · nothing executes without approval · logs and
LLM stay on the laptop · Ruleset fallback for every agent.

## 8. See it run
`docs/WALKTHROUGH.md` pushes real OpenSSH logs through today's system step by step (`python -m logpulse.eval.walkthrough`).

## 9. Built: the team chat (Tue 12:30)
`logpulse/agents/team.py`, page **Ask LogPulse**. The second build's chatbot design, rebuilt on our 6 system bundles,
local Ollama and our UI:
- **Supervisor**: qwen2.5:7b (same model as the writer, so Ollama does not swap models) picks the specialists a question needs; keywords if no LLM; an alert sends all four.
  Code tracks what the chat is about (system + alert), so follow-ups like "and what should we do about it?" work.
- **4 specialists run in parallel (LangGraph `Send`)**, code tools only: Log analysis (alert, top events vs expected,
  components), Correlation (lagged links kept/rejected by the Critic, order of events, nearby and earlier alerts, past
  decisions), Prediction (risk band per system, BGL tested on real incidents, what to watch next), Recommendation
  (runbook actions with confidence, impact and risk; "no action" when nothing fits; actions rejected before are held back).
- **Review** (code): a part of the question nobody covered gets one more specialist, once.
- **Writer** (qwen2.5:7b), at most 3 sentences, then the **gate**: numbers must be in the findings and keep their label
  (item 11: "1267 lines" may not become "1267 error lines"), no "caused"; otherwise the specialists' own sentences are shown.
- **Memory**: each chat is a thread in `runs/chats.sqlite`. **Approve / Reject** buttons in the chat; nothing executes.
- **"Ask about this alert in the chat"** on the incident page opens a chat with all four specialists on that alert.
- The single chat agent (before v4) is still there behind a technical-view switch; MCP and `chat_eval` still use it.
Tests: `tests/test_team_chat.py` (label check, alert + follow-up memory, all-systems question, rejected action held back).

## 10. Two UIs on one backend (Tue 13:00, team picks one)
- **Version A**: Streamlit, `logpulse/ui/app.py` (port 8501). Milestone 3 is on **Investigate an alert** ("What came first",
  "What to expect next", "Check this forecast") and **Ask LogPulse**.
- **Version B**: React, `web/` (look from the second team repo) on a small Starlette API `logpulse/api/web.py` (port 8010,
  no new Python package). Sidebar **Milestone 3** has one heading each: 0 · 10 real log lines, 1 · Correlation,
  2 · Prediction, 3 · Forecasting, 4 · Ask the chatbot. See `web/README.md`.
- Chat streaming (B): server-sent events carry the supervisor's choice, each specialist's card as it finishes, then the
  answer. The answer itself is not streamed token by token because the gate checks the whole text first.
- "Which anomaly is causing this?" routes to Correlation (`caus*`, `correlat*`, `which anomal*`); the reply names links as
  "precedes and predicts" and the closest earlier alert ("came first, not proof"); "causing" is blocked by the gate.
- Version B pages for the presentation (Tue 14:00): **Overview** (what Milestone 3 shows + one real example alert per system,
  picked by `python -m logpulse.eval.demo_examples`), **How the agents work** (flowcharts for the pipeline, the team, correlation,
  prediction and forecasting, each with one real example and its plot), **Systems at risk** (whole-log view per system).
- Tue 14:30, simplified for presenting (user: too much text): Overview = one flowchart + four points + AI models;
  Correlation, Prediction, Forecasting = one page each (flowchart, two lines, result, plot); new **0 · Try 10 log lines**:
  `agents/run10.py` parses pasted lines with the frozen Drain3 bundle (system auto-detected by header layout) and runs
  log analysis, correlation (lagged test between the event types found), prediction, forecasting and recommendation, code only.
- Chats survive an API restart (rebuilt from `runs/chats.sqlite`).
Tests: `tests/test_web_api.py` (8: systems, detail, alerts, examples, plots, 10-line run, chat restart).
