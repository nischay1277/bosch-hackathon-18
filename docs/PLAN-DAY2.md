# LogPulse – Night + Day 2 plan (proposal, the team decides)

Status at the start: Day 1 frozen at `61fe6a8` (copy in `bosch-hackathon-day1`). All new work goes to `bosch-hackathon-18`.
Day 2 checkpoint to answer live: *"Show the end-to-end working solution that correlates, predicts and recommends with clear evidence."*
Naming: the slides have one **Milestone 3** (Correlation + Prediction agents, explainable recommendations). Below,
"Milestone 3" = correlation + prediction (our Phase 3) and "Milestone 4" = Advisor agent + recommendations + final demo
(our Phases 4–5). Hour figures are estimates, not measurements.

---

## A. Decisions for tonight (my recommendation first)
| # | Decision | Recommendation | Why |
|---|---|---|---|
| 1 | LLM for the agents | Keep `llama3.2` (3B) as default; **test one 7–8B model** on Ollama (e.g. `qwen2.5:7b`, ~4.7 GB on D:) with the 10-log demo + one Log Analysis run; switch only if it is clearly more reliable and still < 60 s per call | 3B failed the Parser layout 3/3 and needed nudges to call `propose`; Day 2 adds 3 more agents that call tools. Download needs your OK |
| 2 | New dependencies | `statsmodels` (Granger tests), `mcp` (MCP server). BM25: write it ourselves (~30 lines), no package | CLAUDE.md: ask before adding a dependency |
| 3 | Prediction targets | **BGL** = main supervised prediction with lead time. **HDFS** = early-session prediction (flag a failing block from its first K events). **4 unlabelled** = unsupervised risk score, marked as such | HDFS sessions are not a time series; BGL has labels + time |
| 4 | Team split (new Day 2 team) | 3 tracks with separate files (section F) | parallel work, no merge conflicts |

---

## B. Make Day 1 better (do first, ~4 h). Each item: problem → fix → how we know it worked
**P1 – tonight**
1. **Gate checks claims in the main pipeline (30 min).** Today only the live demo blocks "N new event types" when the facts
   say 0. Move the claim check into `agents/validator.py` so `findings.json` gets it too. *Check:* rerun one dataset;
   gate log shows blocked claims, rerun diff = 0.
2. **Proxifier false positives 0.73 (45 min).** Cause: 16 h of training vs months of test → drift. Fix: take the D2/D5 limits
   from the **validation period** (later in time, never test) and refit the baseline on train + validation before scoring
   test. *Check:* FP rate falls, detection stays ≥ 0.65 (now 0.7663).
3. **Windows volume spike + mix shift at 2% (1–1.5 h).** First a "missed injections" table (each missed unit: every
   detector's score vs its limit) to see *why*, then try (a) 30 s windows (more lines per unit → steadier mix),
   (b) D3 on per-component counts. Choose on **validation** injections, report test. *Check:* mean detection up from 0.51;
   no promise of a number.
4. **BGL severity tiers (30 min).** "High" almost never fires (High-only F1 0.0243, Medium-and-up F1 0.5466). Set the
   High/Medium cut-offs on validation precision. *Check:* High-only precision and recall in `evaluation.json`.
5. **Parser agent LLM (30 min).** Feed the error back when the LLM output is invalid (today only test failures are fed
   back) and add one worked example of a valid layout to the prompt. *Check:* `dry_run_llm("proxifier")` passes, or we
   record that the 3B model cannot (decision A1).
6. **Demo hardening (20 min).** Warm up Ollama when the UI starts; cache the last 10-log result per sample; show a clear
   "rules fallback" note when the LLM times out.

**P2 – only if time:** BGL lag features (previous 1–2 windows of the same midplane; Prediction needs them anyway) ·
Streamlit `use_container_width` warnings → `width="stretch"`.

---

## C. Milestone 3 – Correlation + Prediction agents (~8 h)
| Step | What | Output | Est. |
|---|---|---|---|
| 3.1 Timeline tool `xai/timeline.py` | anomalies + top event types per dataset ordered in time | table + chart data | 45 min |
| 3.2 Causal tool `xai/causal.py` | event-type counts per time bucket; frequent types (≥ 20 occurrences); Granger tests, lag ≤ 3, p < 0.01 after correction | edges (cause, effect, lag, p, strength) + root-cause candidates (out-degree weighted by how early the type appears). Wording: "A precedes and predicts B", never "causes" | 1.5 h |
| 3.3 **Correlation agent** | chooses which anomalies to link; calls timeline + causal tools; a link needs time order + shared component + a significant lag test | event chain with evidence IDs → Critic → gate | 1.5 h |
| 3.4 Prediction tool `detect/predict.py` | BGL: window features at t (counts, error rate, lags) → "anomaly in the next N minutes", N ∈ {15, 30, 60} chosen on validation; LightGBM + SHAP. HDFS: first K events of a session → fails or not. Unlabelled: risk = trend of the anomaly score + precursor event types seen before past flags | P/R/F1/MCC/PR-AUC + **lead time** (minutes from first warning to the labelled burst) | 2.5 h |
| 3.5 **Prediction agent** | picks the horizon, calls the tool, explains the risk | High/Medium/Low (cut-offs from validation) + why (SHAP) → Critic → gate | 1 h |
| 3.6 UI | pages "Event chain" (graph) and "Risk & lead time" | — | 1 h |

**Done when:** BGL and HDFS each show an event chain and a risk score with lead time and metrics; the 4 unlabelled
datasets show an unsupervised risk score marked as such.

---

## D. Milestone 4 – Advisor agent, recommendations, final demo (~7 h)
| Step | What | Est. |
|---|---|---|
| 4.1 Runbooks `knowledge/runbooks/*.md` | one per pattern we actually found (candidates below; confirm each against that dataset's `findings.json` first): OpenSSH brute force / failed logins, BGL hardware + kernel errors, HDFS block receive/replication failures, Proxifier connection failures, Windows CBS/update errors, HealthApp step/sensor bursts. Each: symptoms (event names), checks, actions, expected impact, confidence notes | 1 h |
| 4.2 Runbook search | our own BM25; returns nothing when the match is weak (no made-up advice) | 30 min |
| 4.3 **Advisor agent** | ReAct over read tools (findings, anomalies, evidence, event chain, prediction, runbooks). Answers "Why is X happening?", "What should I do?", "Which system is most at risk?"; every action has confidence + expected impact + evidence IDs → Critic → gate | 2 h |
| 4.4 Human approval | LangGraph `interrupt`: actions are proposals, approve/reject in the UI, nothing executes | 1 h |
| 4.5 UI chat panel | question box → Orchestrator → Advisor; clickable evidence IDs | 1 h |
| 4.6 MCP server `mcp/server.py` | the same tools over MCP (`profile`, `detect`, `get_evidence`, `explain`, `causal_graph`, `predict`, `search_runbooks`), each taking `dataset` | 1–1.5 h |
| 5 Final | one dashboard flow (overview → incident → chain → prediction → actions → chat); rerun diff = 0; "LLM off" demo works; rehearse twice; §9 numbers; 5-min pitch | 2 h |

Agent count for the slide: Orchestrator, Parser, Log Analysis, Critic (Day 1) + Correlation, Prediction, Advisor (Day 2) = **7 agents**.

---

## E. Order and cut list
Tonight: **B1 → B2 → B4 → B5 → B6 → B3** (B3 is the open-ended one, so last), then the cheap section H items
(pytest → evaluation ledger → evidence-ID lookup → judge inject → Responsible AI note, ~2.5 h), then start 3.1–3.2.
Day 2 morning: 3.3–3.6. Midday: 4.1–4.5. Afternoon: 5 (freeze code 2 h before the demo). 4.6 MCP only if 5 is safe.
**Cut first:** MCP server → HDFS early-session prediction → human-approval UI polish → B3 Windows tuning.
**Never cut:** BGL prediction with lead time · event chain on BGL + OpenSSH · Advisor answers with evidence IDs · evaluator.

## F. Team split (if you want one)
| Track | Owns (files) | Items |
|---|---|---|
| 1 Detection + prediction | `detect/`, `eval/` | B2–B4, 3.4, 3.5 |
| 2 Correlation | `xai/timeline.py`, `xai/causal.py`, UI chain page | 3.1–3.3, 3.6 |
| 3 Advisor + demo | `knowledge/`, `agents/advisor.py`, `mcp/`, UI chat | B1, B5, B6, 4.1–4.6 |
One person merges to `main`; every track runs `python -m logpulse.cli run --dataset openssh` (fast) before pushing.

## G. Risks
- 3B model unreliable at tool calling → rules path always works; decision A1.
- One Ollama process serves every call → don't run two full pipelines at once (slows both).
- 16 GB RAM: BGL kNN and HDFS (11M lines) are the heavy steps; run them one at a time.
- Time: Milestone 3 + 4 ≈ 15 h of work. Without a split, use the cut list.

---

## H. Ideas checked against the 16-repo analysis (`D:\bosch-prep\hackathon-kit\REPO-ANALYSIS.md`)
Designed from our problem statement first. Those repos solved *other* statements (chaos, on-call, supply chain:
agents that change running systems); ours analyses logs and recommends, nothing executes. Taken only where it is
better for us.

**Adopt**
| Idea (from the analysis) | Why it is better for us | Where | Est. |
|---|---|---|---|
| Honest evaluation ledger: per case, what the agent said, right or wrong, why | We already store `true_label` / `verdict_correct` for every HDFS/BGL triage verdict but never show it. "Agent triage accuracy" is the measurable answer to "how good are your agents?", and the analysis says honesty is scored | UI page 2 + §9 | 45 min |
| Judges resolve an evidence ID live | Our findings cite evidence IDs; a "paste an evidence ID → raw lines" box proves they are real in one click | UI page 4 | 20 min |
| Someone else injects (the "hidden test" was the biggest checkpoint item, 30 pts, at one event) | Our 10-log page already takes any pasted lines. Add "inject into these lines" (error burst / new event / volume) so a judge breaks normal lines and watches the agents react | UI page 3 | 45 min |
| Confidence capped by evidence: final = min(model, evidence) | For Day 2 the LLM never sets confidence: Prediction risk = calibrated probability from validation; Advisor confidence = min(runbook match strength, prediction confidence). Same rule as "the LLM never produces a number" | 3.5, 4.3 | in those steps |
| Abstain when unsure | Advisor and Correlation say "not enough evidence" instead of guessing (BM25 withhold, no significant lag test → no link) | 3.3, 4.2 | in those steps |
| Predict, then reveal | Prediction demo replays the BGL test timeline: risk rises → reveal the labelled burst → lead time. Stronger than a metrics table | 3.6 | in 3.6 |
| Append-only decision log for approvals | Approve/reject of each recommended action is recorded with time and reason; rejection changes nothing. Cheap audit trail | 4.4 | in 4.4 |
| Pytest for the safety rules | Gate (numbers + claims), Critic `check_proposal`, plan check, masking: small tests are cheap proof and stop regressions tonight | `tests/` | 30 min |
| Responsible AI & Security note (a scored deliverable at other events) | One page: where the LLM is used, how hallucinations are blocked, what needs approval, how data stays local (Ollama, masking, 127.0.0.1) | `docs/RESPONSIBLE-AI.md` | 20 min |
| Event-day craft: feature freeze ~15:00, three timed rehearsals, ≤3-min backup video, submit 30 min early, declare AI assistants on the team form | Sourced from teams who went through the same format | section E | — |

**Already in our design (the analysis confirms it):** LangGraph + SQLite checkpointer, `interrupt` approval, pydantic
outputs, deterministic scoring in code, evidence IDs, rules fallback without a model, UI bound to 127.0.0.1, local LLM
(other teams lost runs to free-tier quotas of ~20 requests/day; Ollama has none).

**Reject (and why)**
| Idea | Why not for us |
|---|---|
| Separate FastAPI action API, kill switch, rollback | Nothing executes in our system: actions are recommendations waiting for approval. An action API adds attack surface and code to explain with no benefit; the MCP server already gives one shared tool layer |
| Docker / OTel / Prometheus stack | Our input is historical log archives, not a running app |
| React front end | Streamlit already works; rewriting the UI overnight risks the demo |
| Bosch-relevant target app (hawkBit / KUKSA) | Our datasets are fixed by the problem statement (LogHub); no target to swap |
