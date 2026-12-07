# LogPulse – Architecture v2 (proposal for Milestone 3 + 4; the team decides)

v1.0 (locked Mon 14:25) is unchanged in principle: **agents decide, tools compute, code gates**, one frozen bundle per
dataset, LangGraph with a SQLite checkpointer, rules fallback for every agent. v2 = what was upgraded tonight +
what Day 2 adds. Status per box: **built** (on `main`), **planned** (in `docs/PLAN-DAY2.md`), **proposed** (needs a team yes).

```mermaid
flowchart TB
  subgraph IN[Input]
    RAW[(6 log archives<br/>streamed, never extracted)]
    Q[/Question in chat<br/>planned/]
    LIVE[/10 pasted or injected lines<br/>built/]
  end

  subgraph AG[Agents - LangGraph, SQLite checkpoints, rules fallback]
    ORC[Orchestrator<br/>plan + route + chat router]
    PAR[Parser agent<br/>layout, tested on 1st chunk]
    LA[Log Analysis agent<br/>investigation loop]
    COR[Correlation agent<br/>planned]
    PRE[Prediction agent<br/>planned]
    ADV[Advisor agent<br/>ReAct + runbooks, planned]
    CRI{Critic<br/>checks vs facts, max 2 rounds}
  end

  subgraph TL[Tools - one layer, exposed over MCP planned]
    DRN[Drain3 frozen templates<br/>+ per-dataset masks]
    DET[Detectors D1 D2 D3 D5 + LightGBM]
    EVI[Evidence: raw lines, SHAP, counterfactual]
    TIM[Timeline + causal links<br/>Granger, planned]
    PRD[Predictor: risk in next N min<br/>+ lead time, planned]
    RB[Runbook search BM25<br/>abstains when weak, planned]
  end

  subgraph GT[Code gate + human]
    GATE[Gate: numbers AND claims<br/>must be in the facts]
    HIT[Human approval<br/>LangGraph interrupt, planned]
    LOG[(Decision log<br/>append-only, planned)]
  end

  OUT[Dashboard: findings, ledger, evidence lookup,<br/>event chain, risk + lead time, chat]

  RAW --> ORC --> PAR --> DRN --> DET --> LA
  LIVE --> ORC
  LA --> EVI
  LA --> CRI
  CRI -- revise --> LA
  CRI --> GATE
  DET --> COR --> TIM
  COR --> CRI
  DET --> PRE --> PRD
  PRE --> CRI
  Q --> ORC --> ADV
  ADV --> RB
  ADV --> CRI
  GATE --> OUT
  GATE --> HIT --> LOG
```

## What changed tonight (built, on `main`)
| Change | Why |
|---|---|
| Gate checks **claims**, not only numbers ("new event types" / "errors" when the facts say 0) | the LLM wrote "2 new event types" when Drain3 found 0; the number check alone let it through |
| Per-dataset Drain3 masks (Proxifier host:port) | one connection event was split into two event types → D2 flagged 69% of normal test windows; false positives 0.73 → 0.07 |
| "New event type" rule picked automatically per dataset | BGL and Proxifier logs are out of order vs the line-based Drain3 freeze; detected from training data only |
| Parser agent prompt: worked example + its own errors fed back | 3B model kept returning invalid layouts (still fails; see proposal P1) |
| Evaluation ledger, evidence-ID lookup, judge inject, safety tests, Responsible AI note | judge-facing proof: agent accuracy vs a baseline, evidence re-read from disk, unseen anomalies planted live |
| Model kept loaded, warm-up, cached demo results | no cold start in the demo |

## Day 2 additions (planned)
| Component | In | Out | Decided by |
|---|---|---|---|
| Timeline tool | anomalies + event counts | ordered events per dataset | code |
| Causal tool | event-type counts per time bucket (types with ≥ 20 occurrences) | edges (cause, effect, lag, p, strength), root-cause candidates. Wording: "precedes and predicts" | code (Granger, `statsmodels`) |
| **Correlation agent** | anomalies + the two tools | event chain with evidence IDs; no link without time order + shared component + significant lag test | LLM chooses what to link → Critic → gate |
| Predictor | window features at t (+ lag features) | P(anomaly in next N min), N ∈ {15, 30, 60} chosen on validation; SHAP; lead time | LightGBM (BGL), early-session model (HDFS), unsupervised risk trend (4 unlabelled, marked) |
| **Prediction agent** | predictor output | High/Medium/Low risk (cut-offs from validation) + why | LLM explains; confidence = calibrated probability, never the LLM's |
| Runbooks + BM25 search | question / pattern | matching runbook sections, or nothing when the match is weak | code |
| **Advisor agent** | question + read tools (findings, evidence, chain, prediction, runbooks) | answer + actions with confidence = min(runbook match, prediction confidence) + evidence IDs | LLM → Critic → gate → **human approval** |
| Approval + decision log | proposed actions | approved / rejected, time, reason; nothing executes | human |
| MCP server | the same tools | `profile, detect, get_evidence, explain, timeline, causal_graph, predict, search_runbooks` (each takes `dataset`) | — |

Agents: Orchestrator, Parser, Log Analysis, Critic (Day 1) + Correlation, Prediction, Advisor = **7**.

## Proposals (need a team yes)
| # | Proposal | Why | Cost |
|---|---|---|---|
| P1 | **Parser agent v2:** code splits the header into tokens; the LLM only labels each token (timestamp / level / component / message start); code builds and tests the regex | both 3B and 7B models fail to write a whole layout; labelling tokens is a much easier task and keeps "code decides" | ~1.5 h |
| P2 | **Model routing:** llama3.2 for routing and naming; qwen2.5:7b (already on D:) only for the Advisor if it answers better in a side-by-side test | bigger model where reasoning matters, small model where speed matters | ~30 min to test |
| P3 | **Drift → re-baseline:** when the Critic sees a detector flag > 20% after training, re-fit the baseline on train + validation instead of only reporting it | turns a caveat into an action; feeds Prediction | ~1 h |
| P4 | **Windows: read 6M lines** instead of 2M (hard rule 6 default) | training has too few, too different windows; more data, not looser limits | ~10 min compute, result unknown |
| P5 | **Agent ledger at scale:** let the agent investigate 20 anomalies per labelled dataset (not ~5) on a background run | 4–5 cases cannot show the agent beats "always confirm" | ~15 min compute per dataset |

## Not adopted (from the 16-repo analysis)
Separate action API, kill switch, rollback (nothing executes here); Docker/OTel stack (our input is archives);
React rewrite (risk). Details: `docs/PLAN-DAY2.md` section H.
