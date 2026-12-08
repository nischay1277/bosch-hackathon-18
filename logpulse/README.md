# `logpulse/` – the Python package

Data flows top to bottom: **ingest → detect → xai → agents → api / ui / mcp / cli**. Each layer only reads what the
layer above wrote. Only the pipeline (`ingest`, `detect`) writes Parquet; everything below it opens DuckDB read-only.

```
raw archive ─ ingest/ ─▶ events.parquet ─ detect/ ─▶ anomalies + evidence ─ xai/ ─▶ explanations, links, ranking
                                                                     │
                                                agents/ (LangGraph) ◀┘ ─▶ code gate ─▶ api/ · ui/ · mcp/ · cli.py
```
`livebot/` is a separate path for one dataset (HDFS replayed live) and plugs into the same `api/`.

## `common/` – shared contracts (ask the team before changing)
| File | Role |
|---|---|
| `config.py` | paths, dataset sources and fixed settings; every module reads its settings from here |
| `schema.py` | data contracts (Pydantic models + table columns), frozen in Phase 0 |
| `ids.py` | stable ids: the same inputs always give the same id, so a rerun diffs to zero |

## `ingest/` – Milestone 1: raw lines → event types
| File | Role |
|---|---|
| `archive.py` | streams lines straight out of the `.zip` / `.tar.gz` archives; nothing is extracted to disk |
| `adapters/` | one adapter per system (`hdfs`, `bgl`, `openssh`, `healthapp`, `proxifier`, `windows`): cuts the header (time, component, level) off a raw line |
| `parser.py` | Drain3 template miner with a fixed, deterministic config |
| `store.py` | full-file parse: archive stream → adapter → Drain3 learn / freeze / match → numbered Parquet parts (resumable) |
| `profile.py` | `profile.json` per system: format facts, components, levels, event types, labels, units |
| `tags.py` | log-level normalisation and keyword tags on template text |
| `naming.py` | plain-English names for event types |
| `explore.py` | loads a slice of one system into pandas (Milestone 1 notebook) |

## `detect/` – Milestone 2: anomaly detection (+ Milestone 3 prediction)
| File | Role |
|---|---|
| `features.py` | units (HDFS block sessions or time windows), the count table, the train baseline |
| `detectors.py` | D1 new event type, D2 count-mix distance, D3 robust spike, D5 IsolationForest; each learns "normal" on train only and freezes its threshold |
| `run.py` | runs the detectors for one system, votes a severity, attaches evidence, SHAP and a counterfactual |
| `predict.py` | risk that an incident starts in the next H minutes, with honest checks (validated on BGL labels) |
| `trends.py` | errors, warnings, timeouts and restarts over time, each marked rising, steady or falling (code only, never reads later periods) |

## `xai/` – explanations and correlation
| File | Role |
|---|---|
| `explain.py` | why the detector flagged one alert: SHAP top features + counterfactual (stored or computed with the frozen detector) |
| `timeline.py` | what happened around one alert, in time order, with a local baseline; sees nothing after the alert ends |
| `causal.py` | lagged-link tool: does event type A precede and predict B? Granger F-test + follow-rate lift; kept if p < 0.01 and lift ≥ 1.5 |
| `rootcause.py` | evidence graph of one alert: kept links as edges, ranking = links it starts × earliness (a candidate, not proof) |

## `agents/` – Milestones 2–4: agents, Critic, code gate
| File | Role |
|---|---|
| `llm.py` | the only place that creates the LLM; no `LLM_MODEL` → `None`, and every agent uses its rules path |
| `validator.py` | **code gate**: numbers, alert / evidence / action ids, IPs, dates and times in agent text must exist in the tool facts |
| `graph.py` | LangGraph run: Orchestrator → per system [Parser agent → ingest tools → Log Analysis → Critic → gate] |
| `orchestrator.py` | plans which systems to run, in what order, and how lines are grouped |
| `parser_agent.py` | decides each system's header layout (design: `docs/PARSER-AGENT.md`) |
| `log_analysis.py`, `investigator.py`, `analysis_tools.py` | Log Analysis agent, its investigation loop and the read tools it calls |
| `incident.py` | Milestone 3 incident graph: Correlation → Prediction → Advisor, each step depends on the last |
| `runbooks.py` | BM25 runbook search (no extra dependency), operator feedback memory, append-only decision log |
| `team.py` | team chat: a supervisor sends each question or alert to up to four specialists on any of the 6 systems |
| `chat.py` | "Ask LogPulse": the agent chooses up to 3 tool calls, then a grounded answer with evidence ids |
| `run10.py` | the whole chain on a handful of pasted lines, streamed stage by stage (Live run page, `cli lines`) |
| `live.py` | live demo helper: a few raw lines through the same agents and frozen models |
| `oncall.py` | on-call replay: walks past logs as if live, groups duplicates, fills an approval inbox |
| `tools.py` | run trace (JSONL) and masking of IPs / hostnames before text could go to a hosted LLM |

## `livebot/` – Milestone 4: live HDFS assistant (one dataset)
Replays the HDFS log as if live, groups anomalies into incidents, and lets a supervisor and four specialists investigate.
Needs `data/processed/hdfs/live.db` (`python -m logpulse.livebot.prepare`, about 3 minutes) and the unzipped HDFS log.

| File | Role |
|---|---|
| `engine.py`, `detector.py`, `classify.py` | log replay, the live detector (rules + model, no chat AI), raw HDFS line → event id |
| `supervisor.py`, `specialists.py`, `tools.py` | one LangGraph supervisor managing four specialists, each its own small LangGraph, and the tools they call |
| `analysis.py` | the real work behind the agents: statistics, models and rules (no chat AI) |
| `verify.py`, `checks.py` | every number, time, server, file piece and folder in AI text must come from a tool; quick checks |
| `llm.py`, `keys.py`, `mask.py` | chat model (Ollama by default, or Groq via `LIVEBOT_LLM`); Groq keys from `.env`; server addresses masked before a hosted model |
| `service.py`, `bus.py`, `memory.py` | chats and background work; agent progress to the page; append-only record of people's decisions |
| `runbook.py`, `runbooks/` | the assistant's own three HDFS runbooks and their reader |
| `prepare.py`, `config.py` | one-time preparation of `live.db`; every path the assistant uses |

## Interfaces
| Path | Role |
|---|---|
| `api/web.py` | Starlette JSON + server-sent-events API for the React website (`web/`); also serves the built site in Docker |
| `api/m1.py` | read-only API for the Milestone 1 OpenStack and HDFS dashboards |
| `api/livebot.py` | live assistant endpoints (`/api/livebot/...`), added to the same API |
| `mcp/server.py`, `mcp/client.py` | MCP server (stdio JSON-RPC) with the same read tools, and the client our agents use with `LOGPULSE_TOOLS=mcp` |
| `ui/app.py`, `ui/theme.py` | Streamlit dashboard (version A) and its theme |
| `cli.py` | `python -m logpulse.cli {parse,units,profile,accuracy,detect,evaluate,run,lines}` |

## `eval/` – how every result in the README was measured
| File | Measures |
|---|---|
| `evaluator.py` | precision / recall / F1 / MCC on the held-out test split (HDFS, BGL) |
| `inject.py` | injected synthetic anomalies for unlabelled systems (marked SYNTHETIC) |
| `parser_accuracy.py` | HDFS grouping / parsing accuracy against the official templates |
| `rerun_diff.py` | determinism: run detection twice and diff the outputs (must be 0) |
| `agent_eval.py`, `chat_eval.py`, `incident_eval.py` | does each agent add value over its rules path? |
| `team_eval.py` | team chat in 4 categories: trick questions, no peeking at the future, follow-up memory, LLM-off parity |
| `demo_examples.py`, `walkthrough.py` | pick demo alerts; print real OpenSSH lines through every step |
| `predict_framings/` | prediction framings that were tried and rejected (kept so the negative results can be reproduced) |
