# LogPulse walkthrough: real logs through every step (for the team)

Everything below is copied from one real run on Tue 8 Dec (laptop, RTX 3050, local Ollama:
llama3.2 for quick steps, qwen2.5:7b for the agents). Rerun it yourself:

```
python -m logpulse.eval.walkthrough            # local LLM, about 2.5 min (this run: 138.6 s)
python -m logpulse.eval.walkthrough --rules    # no LLM, rules path only
```

It prints every step and saves `artifacts/walkthrough.json`. It keeps the demo clean: run index goes to
`runs/eval_threads.jsonl`, decisions to `runs/walkthrough_decisions.jsonl`.

The target architecture is `docs/ARCHITECTURE-V4.md` (flowchart in its §3). This walkthrough shows **today's
system**; §6 below says what v4 changes. The one rule behind everything: **agents decide, tools compute, code gates.**

## 0. Before any agent runs: the data plane (built once per system)

```
raw archive (streamed, never extracted) -> adapter (header / message) -> Drain3 templates (frozen after train)
-> events.parquet -> units (sessions or time windows) -> counts -> detectors D1 D2 D3 D5 (+ LightGBM on HDFS/BGL)
-> anomalies + evidence (+ SHAP, counterfactual)
```

OpenSSH, the system we use here (tool `profile`): **655,147 events**, 2000-12-10 to 2001-01-07, no labels, so it is
scored with injected synthetic anomalies: **detection rate 0.91, false-positive rate 0.0263**.
Code: `logpulse/ingest/`, `logpulse/detect/`, `logpulse/xai/`.

## 1. Ten raw lines, system not told (page "Try 10 logs", `agents/live.py`)

Input (first 3 of 10):
```
Dec 13 18:05:00 LabSZ sshd[6251]: Did not receive identification string from 218.5.76.147
Dec 13 18:05:01 LabSZ sshd[6253]: Did not receive identification string from 218.5.76.147
Dec 13 18:05:02 LabSZ sshd[6254]: Did not receive identification string from 218.5.76.147
```

| Step | Decided by | What happened (real output) |
|---|---|---|
| Orchestrator agent | LLM | Routed to the **openssh** bundle (it tried every saved layout first) |
| Parser agent | saved layout | Split 10/10 headers with the saved layout (tested on 200,000 lines) |
| Drain3 template tool | frozen state | 10 lines → 1 event type, 0 lines of new event types |
| Detector tools | frozen thresholds | 0 of 3 detectors flag these lines → severity **normal** |
| Log Analysis agent | LLM | Verdict **downgrade**: no errors, no new event types, all detectors below their thresholds |
| Critic | rules check | Accepted: supported by the baseline comparison |
| Code gate | code | Passed: every number and claim is in the facts |

Then the judge test: the same lines with an **injected error burst** (lines 4–9 now carry the training error event
"Failed Login Attempt" at level ERROR; the agents are not told). Detectors: **1 of 3 flag → Medium**; Log Analysis
verdict **escalate**; Critic accepted; gate passed.

> **Found by this run:** the escalate sentence says the lines are "above expected threshold … (score: 1.26,
> threshold: 3.5)". 1.26 is below 3.5. Every number exists in the facts, so the number gate passed it. Fix =
> v4 item 11 (meaning check), step 1 of the build order.

## 2. One real alert, through the tools (the same 9 tools the MCP server exposes)

The demo alert **A-bd751967d5c3e51c**, OpenSSH, 12 Dec 04:25–04:30.

| Tool | Real output |
|---|---|
| `detect` | 2 latest High alerts; this one: "D3: 602 error lines (z=3.5), 1267 lines (z=3.9)" |
| `explain` | Failed Login Attempt **181** in the window vs **32.6** expected; Authentication Failure 181 vs 32.6; Connection Closed 143 vs 30.1 |
| `causal_graph` | "Failed Login Attempt **precedes and predicts** Authentication Failure": lag 1 min, Granger p = 2.74e-21, lift **3.95** (follows 79% of the time vs 20% base); Connection Closed → Authentication Failure, lag 10 min, lift 3.8 |
| `predict` | risk 0.6192, band **Low**, marked "unsupervised risk (no labels, NOT validated)" |
| `search_runbooks` | "failed password authentication" → **RB-SSH-BRUTEFORCE** (score 9.58) with 4 actions SSH-1…SSH-4 |
| `get_evidence` | one evidence item, E-efc6084ce68e40e8: window stats, "1267 lines (z=3.9), 602 error lines (z=3.5), 0 new event types; split=train" |

Note for Q&A: this alert lies in the **training period** (`split=train`). Detection here is unsupervised, so that is
fine, but say so if a judge asks.

## 3. The incident team on that alert (page "Investigate an alert", `agents/incident.py`)

One LangGraph run, **87.1 s** with qwen2.5:7b, then it **paused for a human** (`interrupt`).

| # | Step | Decided by | What happened (real output) |
|---|---|---|---|
| 1 | Timeline tool | code | 10 event types from 03:25 to the end of the anomaly, **nothing after it**; 2 other anomalies within 6 h |
| 2 | Correlation agent | LLM | proposed 4 event pairs to test |
| 3 | Lagged-link tool | code | ran 4 tests: Granger F-test + follow-rate lift |
| 4 | Critic | rules | kept 4 links, rejected 0 (rule: cause first, p < 0.01, lift ≥ 1.5) |
| 5 | Risk tool | code | band Low (unsupervised, not validated) |
| 6 | Prediction agent | LLM | watch for T8, T6; escalate = yes |
| 7 | Critic | rules | watch list and escalation are supported (escalation allowed because the alert is High) |
| 8 | Route | code | → Advisor (only High or escalated incidents get one) |
| 9 | Runbook search tool | code | 3 queries → 1 runbook above score 5.0 |
| 10 | Advisor agent | LLM | proposed 3 actions; summary: likely brute-force, check for successful logins first, then tighten authentication |
| 11 | Critic | rules | actions come from retrieved runbooks; summary grounded |
| 12 | Human approval | person | **graph paused**; nothing executes |

Proposed actions (confidence and impact come from the runbook and the match, not from the LLM):

| Action | Confidence | Expected impact |
|---|---|---|
| SSH-4 Check the auth log for any "Accepted password" from the same IPs | High | tells you whether an attempt succeeded |
| SSH-3 Lower MaxAuthTries to 3 and add LoginGraceTime 30 | High | fewer guesses per connection |
| SSH-2 Disable password login, keys only | High | password guessing can no longer succeed |

The walkthrough then answered as a person would: rejected one, approved one → "1 approved, 1 rejected. Nothing
executes: approved actions are handed to the on-call engineer; every decision is logged." Rejected actions are
remembered and the Advisor sees them next time.

> **Found by this run:** the Advisor chose SSH-4, SSH-3, SSH-2 this time; the demo script expected SSH-1 ("Block
> the top offending source IPs"). The LLM's pick varies between runs, so `DEMO-BRIEF-M3.md` step 5 now says
> "reject one". The Prediction agent's sentence also says "high severity risk" while the risk band is Low (it means
> the alert's severity); wording only, the decision itself was checked.

## 4. The chatbot (page "Ask LogPulse", `agents/chat.py`)

Question: *"Why did the login server alert A-bd751967d5c3e51c happen, and what should we do?"*

- The LLM chose the tools: `explain_anomaly(openssh, A-bd751967d5c3e51c)` and `find_runbook(openssh)`.
- Answer (gate: passed, evidence ids A-bd751967d5c3e51c, E-efc6084ce68e40e8): *"The login server experienced a high
  severity alert due to 602 authentication failure errors and 1267 error lines, indicating potential brute-force
  login attempts … Next steps include blocking the top offending source IPs (SSH-1), disabling password login
  (SSH-2), reducing MaxAuthTries to 3 and setting LoginGraceTime to 30 (SSH-3), and checking the auth log for
  accepted passwords from the same IPs (SSH-4)."*

> **Found by this run:** the facts say **602 error lines and 1267 lines in total**; the answer says "1267 error
> lines". Same problem as in step 1: right numbers, wrong label, gate passed. Until item 11 is built, the chat
> answers in the demo should be read before quoting numbers from them.

Today the chat forgets the previous question and lives on its own tab. v4 adds memory and an "Ask about this
alert" box in the incident view (items 3 and 10).

## 5. MCP: the same tools for any other agent or IDE (`mcp/server.py`)

The client started the server over stdio and listed **9 tools**: risk_overview, profile, detect, get_evidence,
explain, causal_graph, predict, search_runbooks, investigate_incident. `risk_overview` returned, for example,
BGL "Incident now" (supervised), Proxifier **High** (unsupervised: 1 High alert in the last day vs 0.0 usual),
Windows Low. No tool can approve an action.

## 6. What v4 changes in this flow

| Today | v4 |
|---|---|
| Chat and incidents are two separate graphs | one supervisor graph; alerts get a fixed plan, questions let the LLM pick specialists |
| Agents run one after another (87 s) | Log Analysis and Correlation in parallel; live "working / done" per agent |
| Gate checks that numbers exist | also ids, IPs, times, "caused" wording, and that each number keeps its label |
| HDFS has no lead time | early warning from the first 60 s of a block |
| Chat has no memory, separate tab | memory per thread + "Ask about this alert" in the incident view |
| Correlation = lagged links | + common factors, similar past incidents (with human decisions), impact estimate |

## 7. Where each step lives

| Step | Code |
|---|---|
| Streaming the archives, adapters, Drain3 | `logpulse/ingest/archive.py`, `ingest/adapters/`, `ingest/parser.py` |
| Units, counts, detectors, LightGBM | `logpulse/detect/` |
| SHAP, counterfactual, timeline, lagged links | `logpulse/xai/` |
| Risk forecast | `logpulse/detect/predict.py` |
| 10-line live run | `logpulse/agents/live.py` |
| Incident team + approval | `logpulse/agents/incident.py`, `agents/runbooks.py`, `knowledge/runbooks/` |
| Chatbot | `logpulse/agents/chat.py` |
| Number gate | `logpulse/agents/validator.py` |
| LLM choice + fallback | `logpulse/agents/llm.py` |
| MCP server / client | `logpulse/mcp/server.py`, `mcp/client.py` |
| Dashboard | `logpulse/ui/app.py`, `ui/theme.py` |
| Evals and this walkthrough | `logpulse/eval/` |
