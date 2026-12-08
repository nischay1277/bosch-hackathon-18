# `docs/` – documentation index

Start with **PROJECT-CONTEXT.md**: it is the source of truth (problem, datasets, rules, measured results in §9).

## Current
| File | Read it for |
|---|---|
| [PROJECT-CONTEXT.md](PROJECT-CONTEXT.md) | problem, architecture, datasets, evaluation rules, decisions log, measured results (§9) |
| [ARCHITECTURE-V4.md](ARCHITECTURE-V4.md) | current design (adopted Tue 8 Dec): one system from both team repos, team chat, build order |
| [WALKTHROUGH.md](WALKTHROUGH.md) | real OpenSSH lines pushed through every step, with what each step printed |
| [DEMO-TERMINAL.md](DEMO-TERMINAL.md) | run any log lines from a terminal (`cli lines`), how to read the output, Docker Q&A |
| [RESPONSIBLE-AI.md](RESPONSIBLE-AI.md) | where AI is used, how hallucinations are controlled, human approval, data and secrets, known limits |
| [PARSER-AGENT.md](PARSER-AGENT.md) | design of the Parser agent (propose, test on the first chunk, fallback) |

## Milestone history (kept so decisions can be traced)
| File | What it was |
|---|---|
| [ARCHITECTURE-V3.md](ARCHITECTURE-V3.md) | Milestone 3 build: Correlation, Prediction, Advisor agents + MCP |
| [ARCHITECTURE-V2.md](ARCHITECTURE-V2.md) | proposal for Milestones 3 + 4 (superseded by V3, V4) |
| [DEMO-BRIEF-M3.md](DEMO-BRIEF-M3.md) | Milestone 3 demo script |
| [DEMO-BRIEF.md](DEMO-BRIEF.md) | Day 1 (Milestone 2) team brief: architecture + demo |
| [WORKFLOW.md](WORKFLOW.md) | Day 1 workflow: orchestrator + 3 agents |
| [PLAN-DAY2.md](PLAN-DAY2.md) | night + Day 2 plan |

## Data files
| Path | What it is |
|---|---|
| `screenshots/` | website screenshots used in the main README (live assistant, overview, systems at risk, evidence graph, trends, HDFS dashboard) |
| `samples/<system>.log` | 200 real lines per system, for picking random lines in a demo (`cli lines --file … --pick 10`) |
| `demo_examples.json` | the demo alert chosen per system (`logpulse/eval/demo_examples.py`) |
