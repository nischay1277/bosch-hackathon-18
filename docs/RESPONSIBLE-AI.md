# LogPulse – Responsible AI & Security note (one page)

**What the system does:** reads historical log archives, flags unusual behaviour with evidence, and (Day 2) correlates,
predicts and recommends. **It never changes any system.** Recommended actions are proposals that wait for a human.

## Where AI is used
| Part | Model | What it may do | What it may NOT do |
|---|---|---|---|
| Orchestrator agent | llama3.2 (3B, local Ollama) | choose which detectors to run; route 10 pasted lines to a system | drop required detectors (code plan check adds D1, D2, D3, D5, and LightGBM on labelled data back) |
| Parser agent | same | propose a header layout | be adopted without passing a test on the whole first chunk (≥ 99% lines split); fallback = built-in adapter |
| Template naming | same | give the top 40 event types readable names | change templates or counts |
| Log Analysis agent | same | pick anomalies, call tools, propose confirm / downgrade / escalate + a reason | produce numbers; change severity without the Critic's acceptance |
| Detectors | Drain3, robust z-score, kNN cosine distance, IsolationForest, LightGBM (HDFS/BGL) | score units with thresholds frozen on train/validation | see test labels or be tuned on test |

## How hallucinations are controlled
1. **The LLM never produces a number.** The code gate checks every number in agent text against the facts the tools
   produced; anything not found → the agent's sentence is replaced by the rules text.
2. **Claims are checked too:** a reason may not claim new event types or errors that the facts say are 0.
3. **Critic agent:** rejects verdicts the facts do not support (e.g. "downgrade" while there are error lines); the agent
   gets one more round with the feedback.
4. **Structured outputs** (pydantic) for every LLM decision; invalid output = rules path.
5. **Rules fallback everywhere:** with no LLM (`LLM_MODEL` empty) or on timeout (60 s), every agent still finishes.
6. Safety rules are covered by tests: `python -m pytest -q`.

## Human approval
Day 1: nothing executes, so there is nothing to approve. Day 2 (planned): the Advisor's actions are proposals; a
LangGraph `interrupt` stops the run until a person approves or rejects in the UI; every decision goes to an
append-only log; a rejection changes nothing.

## Data and secrets
- **The LLM runs locally** (Ollama on this laptop): log text never leaves the machine. IPs and hostnames are still masked
  before any text reaches an LLM, so a hosted model could be swapped in safely.
- Keys (if a hosted model is ever used) live only in `.env`, which is gitignored. No key is hard-coded.
- Raw data, processed data and models stay out of git. The dashboard binds to 127.0.0.1 only. The repo is private.

## Evaluation honesty
- Chronological 60/20/20 split per dataset; thresholds chosen on train/validation, then frozen; test is never tuned on.
- Labels (HDFS, BGL) are used only to report results; the agents never see them.
- The 4 unlabelled datasets are scored with **synthetic injected anomalies**, always marked SYNTHETIC.
- The dashboard shows an evaluation ledger: each case the agent judged, and whether it was right.
- Rerun diff = 0: same input, same output.

## Known limits (say them before a judge finds them)
- llama3.2 3B (and qwen2.5 7B) fail to write a parser layout; the built-in layouts are used.
- Windows: mean synthetic detection 0.51 (volume and mix changes hide in bursty logs; only 2M lines read).
- BGL: LightGBM F1 0.5469; the "High" tier rarely fires.
- The agent investigates only the top few anomalies per dataset; on HDFS/BGL it matched the "always confirm" baseline.
- The 10-line live demo scores 10 lines as one unit, shorter than a typical session/window.

## AI assistants used to build this
Claude Code (Anthropic) was used for coding and documentation, and must be declared on the team form.
