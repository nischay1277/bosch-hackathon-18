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

6 High test-period incidents per system; the agents never see logs after the incident. "Watch margin" = share of
watched events that really appeared in the window after the incident, minus how often they appear in any window
that long (chance). `python -m logpulse.eval.incident_eval --n 6` → `artifacts/incident_eval_<model>.json`.

| System | Links kept by the Critic: rules · qwen2.5:7b · llama3.2 | Incidents with a chain: rules · qwen · llama | Watch margin: rules · qwen · llama | Median time: rules · qwen · llama |
|---|---|---|---|---|
| OpenSSH | 13/24 · **18/24** · 18/24 | 4 · **6** · 6 of 6 | +0.25 · **+0.32** · +0.27 | 2 s · 69 s · 18 s |
| Proxifier | 22/24 · **24/24** · 23/24 | 6 · 6 · 6 | +0.71 · **+0.91** · +0.91 | 2 s · 62 s · 45 s |
| HealthApp | 12/24 · 12/32 · 12/28 | 4 · 4 · 4 | +0.52 · **+0.56** · +0.54 | 2 s · 73 s · 23 s |
| BGL | 13/24 · 17/34 · 15/28 | 5 · 5 · **6** | −0.04 · −0.02 · −0.03 | 2 s · 74 s · 28 s |
| Windows | 0/14 · 0/35 (qwen only) | 0 · 0 | +0.67 · **+1.00** | 1 s · 66 s |
| HDFS | 12/12 · 12/12 (qwen only) | 3 · 3 | no watch list (sessions) | 1 s · 49 s |

What this says:
* The LLM Correlation agent finds more supported links than the fixed "consecutive events" rule on OpenSSH,
  Proxifier and BGL, and a chain in every OpenSSH incident (rules: 4 of 6). It also proposes more pairs that the
  Critic rejects (HealthApp, Windows): the statistical test, not the LLM, decides what is kept.
* The Prediction agent's watch lists beat chance by more than the rules path on every system that has them,
  except BGL, where nothing either path watched appeared (an honest failure: BGL alerts are bursts of new event types).
* Model choice: llama3.2 is 2.5–4× faster, but its outputs needed **13 Critic fixes** on these 24 incidents vs **3**
  for qwen2.5:7b. We keep qwen2.5:7b for the reasoning agents and llama3.2 for single fast steps
  (`LLM_MODEL_REASONING=ollama:llama3.2` is the fallback if the demo laptop is slow).
* Rules path ~2 s, LLM path about a minute on the RTX 3050 (qwen runs partly on CPU).
* Chat agent (`eval/chat_eval.py`, 22 questions): routes 21/22 questions to the right tool with qwen2.5:7b (named 8/8, plain-English 8/8, held-out 5/6) vs 18/22 rules-only; 0 made-up ids reached a tool; 21/21 LLM answers passed the number gate; median 23.7 s. The prompt and router were tuned on the first 16; the 6 held-out questions were written afterwards and not tuned on. The one miss: "Is the Blue Gene machine likely to have trouble soon?" went to the risk overview instead of the forecast.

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
