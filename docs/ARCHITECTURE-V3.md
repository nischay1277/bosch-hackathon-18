# LogPulse – Architecture v3 (Milestone 3, as built on `main`)

**Principle:** agents decide, tools compute, code gates, and a human approves.
**When we use an agent (rule adopted 8 Dec):** only where the next step depends on what was just found. Fixed
procedures run as code, and an agent must prove its value with a number. Where it doesn't (triage below), it loses
that power.

```mermaid
flowchart LR
  subgraph D1[Day 1 pipeline - per dataset bundle]
    RAW[(6 log archives)] --> ORC[Orchestrator<br/>fixed plan, code] --> PAR[Parser agent<br/>layout, tested] --> DRN[Drain3 tool] --> DET[Detectors D1 D2 D3 D5<br/>+ LightGBM]
    DET --> LA[Log Analysis agent<br/>investigates, explains] --> CR1{Critic} --> G1[Code gate<br/>numbers + claims]
    CR1 -- downgrade --> HQ[Human review queue<br/>agent cannot silence an alert]
  end
  subgraph M3[Incident response - LangGraph, SQLite checkpoints]
    TL[Timeline tool<br/>no future data] --> CA[Correlation agent<br/>chooses pairs to test]
    CA --> LL[Lagged-link tool<br/>Granger + lift] --> CR2{Critic<br/>cause first, p<0.01, lift>=1.5}
    CR2 -- reasons, 1 retry --> CA
    CR2 --> PA[Prediction agent<br/>watch list + escalate?]
    RISK[Risk tool<br/>validated on BGL] --> PA
    PA --> CR3{Critic<br/>watch from links/incident,<br/>escalation vs risk}
    CR3 --> RT{Route - code}
    RT -- escalate or High --> AA[Advisor agent<br/>writes searches, picks actions]
    RT -- else --> W[Keep watching]
    AA --> RB[Runbook BM25<br/>abstains when weak] --> AA
    MEM[(Feedback memory)] --> AA
    AA --> CR4{Critic<br/>actions from runbooks,<br/>past rejections withheld} --> H[Human approval<br/>LangGraph interrupt] --> LOG[(decisions.jsonl<br/>append-only)]
    LOG -.recalled next time.-> MEM
  end
  G1 --> TL
  OC[On-call loop - code<br/>replays logs, triggers on High,<br/>groups duplicates, budget] --> TL
  Q[/Chat question/] --> CH[Orchestrator agent - chat<br/>chooses up to 3 tools,<br/>can delegate to the incident team] --> CR5{Critic + gate}
  CH -. investigate_incident .-> TL
```

## Agents and why each is an agent

| Agent | What it decides (depends on findings) | Tools (code) | Guardrail (code) | LLM |
|---|---|---|---|---|
| Parser | header layout for an unknown format | regex tester on the first chunk | must split ≥ 99 %; ≤ 3 tries; built-in fallback | fast |
| Log Analysis | which anomalies to open, which evidence to read, verdict + reason | baseline compare, log lines, SHAP | Critic + gate; **downgrades go to a human** | fast |
| Correlation | which event pairs to test as "A precedes and predicts B" | timeline, lagged-link (Granger F-test + follow-rate lift) | cause first in this incident, p < 0.01, lift ≥ 1.5; 1 retry with reasons | reasoning |
| Prediction | what to watch for next and whether to escalate | risk tool (validated on BGL), accepted links | watch items only from links or this incident; escalation must match risk band/severity; no risk words the tool didn't give | reasoning |
| Advisor | runbook search queries; which actions fit | BM25 runbook search, feedback memory | abstains when no runbook scores ≥ 5; actions only from retrieved runbooks; previously rejected actions withheld; confidence computed by code | reasoning |
| Orchestrator (chat mode) | which tools answer the question, or hand the anomaly to the incident team | risk overview, top incidents, explain anomaly, runbooks, profile, investigate_incident | refuses calls with unseen anomaly ids; system looked up by code; numbers gated | reasoning |
| Critic | (rules) accept / reject / send back | — | — | none |

**Autonomy with oversight (on-call replay, page 7):** code triggers on High anomalies, attaches duplicates at the
same location within 60 min to the open incident, and caps investigations per replay. The incident team then runs by
itself, and every action lands in an approval inbox. Example: HDFS, 6 busiest hours, 3,832 High sessions → 1
investigation, 3,831 attached.

**Moved to code tonight** (fixed procedures, no findings-dependent choice): the Orchestrator's plan and the detector
choice (the LLM is used only if asked). **Model routing:** `LLM_MODEL` (llama3.2, fast steps) and
`LLM_MODEL_REASONING` (qwen2.5:7b, multi-step agents). Both are local (Ollama), so no log text leaves the laptop.

## Decisions taken tonight, with the measurement behind each

| Decision | Measured | Where |
|---|---|---|
| An agent may not lower severity on its own; a downgrade waits for a human | BGL, 60 flagged test windows: letting the agent downgrade removed **2 of 15 real anomalies** to drop **1 of 45 false alarms** (same on llama3.2 and qwen2.5:7b) | `eval/agent_eval.py`, `investigator.apply_verdict` |
| Prediction = system-wide risk from alert recency, chosen on validation over LightGBM | BGL test, next 60 min: PR-AUC **0.21** vs base rate **0.137**; High band precision 0.23, recall 0.49; **34 of 123** alert onsets warned, median lead **50 min**. LightGBM lost on validation (0.106 vs 0.123) | `detect/predict.py` |
| Not adopted: per-midplane prediction, single precursor events, HDFS early warning | test PR-AUC 0.03 (base 0.005); no precursor kept its lift on test (combined precision 0.116 < base 0.137); failing HDFS blocks finish within seconds, so there is no lead time | `eval/predict_framings/` |
| Unlabelled systems get an "unsupervised risk" trend, always marked not validated | 1–23 flagged windows per split: too few to train or test a predictor | `detect/predict.py` |
| Agents never see data after the incident; the UI's "reveal" checks their watch list afterwards | watch-list hit rate vs base rate, below | `xai/timeline.py`, `eval/incident_eval.py` |

## How well the incident graph works (measured)

Filled from `artifacts/incident_eval.json` (6 High test-period incidents per system, rules path vs LLM agents).
See the dashboard, page 6, tab "How well does it work?".

## MCP server (Phase 4)

`logpulse/mcp/server.py` exposes the agents' read tools to any MCP client over stdio (JSON-RPC 2.0, protocol
versions 2025-06-18 / 2025-03-26 / 2024-11-05). It is written on the protocol itself, so it adds no package.

| Tool | What it returns |
|---|---|
| `risk_overview` | risk band per system now, High anomalies in the last day vs usual |
| `profile` | size, time range, labels, detection quality of one system |
| `detect` | latest High anomalies (read-only: detection is not rerun) |
| `get_evidence` | evidence rows by evidence id, or all evidence of an anomaly id |
| `explain` | the anomaly's event types in time order vs their normal level |
| `causal_graph` | Granger + lift tests of the anomaly's event pairs ("precedes and predicts") |
| `predict` | risk band now and how it was measured |
| `search_runbooks` | BM25 runbook hits; abstains when weak |
| `investigate_incident` | runs the incident agents; actions wait for a human in the dashboard |

Guardrails: read-only (only `investigate_incident` writes, to `runs/`); no tool can approve or run an action;
IPs and hostnames are masked in every result (the client may be a hosted LLM); a bad dataset or made-up id
returns `isError` with the reason. Our own Orchestrator agent calls its tools through the server when
`LOGPULSE_TOOLS=mcp` (`logpulse/mcp/client.py`); its answers are identical to the in-process path (test).

## Not built (honest)

* Docker: not installed on the demo laptop; the app runs from the venv. The rules path makes every page work with no LLM.
