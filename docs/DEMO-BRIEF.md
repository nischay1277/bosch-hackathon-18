# LogPulse – Team brief: architecture + demo (Day 1, Milestone 2)

Read this once before the demo. Everything here matches the code on `main` and the numbers come from the
latest full run (`runs/m2-final.jsonl` + `runs/m2-final-bgl.jsonl`, `artifacts/<dataset>/evaluation.json`). Deeper detail: `docs/PROJECT-CONTEXT.md`.

---

## 1. The 20-second pitch
LogPulse learns what "normal" looks like in each system's logs, flags what is different **with the exact log
lines as proof**, and lets LLM agents investigate and explain each flag. **ML does the detecting, agents do the
reasoning, code checks every number.** Six real systems (HDFS, BGL, Windows, HealthApp, OpenSSH, Proxifier),
one frozen "bundle" per system, everything runs locally (LLM = llama3.2 on Ollama, no cloud key).

Principle to repeat: **agents decide, tools compute, code gates.**

---

## 2. Stack (what to say when asked "what are you using?")
| Part | What we use | Why |
|---|---|---|
| Agent framework | **LangGraph** state graph + **SqliteSaver** checkpointer | real agent graph, resumable by `thread_id` |
| LLM | **llama3.2 (3B) on Ollama, local** via LangChain `init_chat_model("ollama:llama3.2")`; temperature 0, seed 42, 512-token cap, 60 s timeout | free, private (logs never leave the laptop), deterministic settings. Gemini is a one-line switch in `.env` |
| Log parsing | **Drain3** (learn on the first 60% → freeze → match the rest) | turns millions of lines into a few hundred event types |
| Detectors | D1 new event type · D2 count-vector distance (kNN cosine) · D3 robust z-score spike · D5 **IsolationForest** · **LightGBM** (labelled HDFS/BGL only) | each catches a different kind of anomaly |
| Explanations | **SHAP** + counterfactual on flagged units | "why was this flagged" with numbers |
| Data | Parquet + DuckDB (read-only for UI/agents) | fast, single writer |
| UI | **Streamlit** on 127.0.0.1:8501 | 5 pages, see §6 |

---

## 3. Architecture (the diagram on page 1 of the dashboard)
```
raw archive (.zip/.tar.gz, streamed, never extracted)
  → Orchestrator agent (LLM: plan + which detectors to run; code "plan check" adds back required ones)
  → Parser agent (LLM proposes a header layout; code tests it on the whole first chunk; ≤3 tries; else built-in)
  → Drain3 tool (frozen templates → event type per line; LLM names the top 40 event types)
  → Units + counts (HDFS: block sessions · BGL: midplane × 30 min · others: time windows)
  → Detectors (frozen thresholds chosen on train/validation, never on test)
  → Evidence tool (raw line numbers, SHAP, counterfactual)
  → Log Analysis agent (LLM investigation loop with tools)  ⇄  Critic agent (≤2 rounds, sends it back)
  → Code gate (every number in the text must exist in the facts)
  → findings.json + analysis.json → dashboard
```

### Every component: in → out → who decides
| Component | Input | Output | Decided by |
|---|---|---|---|
| **Orchestrator agent** | dataset profile | plan: which detectors to run | LLM, then code plan check (D1, D2, D3, D5 always; LightGBM always on labelled data) |
| **Parser agent** | 200 sample lines | header regex → ts, component, level, message (`layout.json`) | LLM proposes, code tests on the whole first chunk; saved and reused |
| **Drain3 tool** | message text | event type id (template), category (error/security/timeout/...) | frozen state (no LLM) |
| **Units + counts** | events | one row per session/window: share + log count of each event type, error rate, new types | code |
| **Detectors** | unit features | score + flag per detector, severity | frozen ML models |
| **Evidence tool** | flagged unit | raw log lines (file + line numbers), SHAP top features, counterfactual | code |
| **Log Analysis agent** | anomaly list + tools | per anomaly: confirm / downgrade / escalate + one-sentence reason | **LLM agent** (chooses what to open and which tools to call) |
| **Critic agent** | the proposals + the same tool facts | accept / reject with reason; drops a drifting detector (>20% flagged after training) and re-runs | code rules; rejected proposals go back to the agent (≤2 rounds) |
| **Code gate** | the final text | pass / block (numbers and claims must be in the facts) | code |

### Where the LLM is actually used (be precise if asked)
1. **Orchestrator** – picks the detector plan (code adds back any required detector it drops).
2. **Parser agent** – proposes the header layout (regex + fields); code tests it before it is adopted.
   **Be honest if asked:** all 6 saved layouts came from the built-in adapters (made before the LLM was on, and
   reused because they still pass). In a live test llama3.2 (3B) failed all 3 tries on Proxifier (invalid layouts),
   so the code test rejected it and the built-in adapter stayed. That is the guardrail working; a bigger model
   (Gemini, llama3.1 8B) is the upgrade. Page 5 has a button to run this live (~1 min per try).
3. **Template naming** – short names for the top 40 event types per dataset (cached).
4. **Log Analysis agent** – the investigation loop: tools `list_candidates`, `compare_to_baseline`,
   `get_log_lines`, `get_explanation`, `propose`, `finish`; budget 14 tool calls / 180 s; if llama3.2 does not
   call `propose`, it is nudged, then asked for a structured verdict.
5. **Live 10-log demo** – the Orchestrator routes the lines to a system, the Log Analysis agent gives the verdict.

The LLM **never produces a number** and never decides alone: every proposal is checked by the Critic and the gate.
If Ollama is down, every agent falls back to its rules path and the pipeline still finishes.

---

## 4. Detectors – what each one catches
| Detector | Catches | Threshold |
|---|---|---|
| D1 new event type | a message type never seen in training (new error, new component) | validation 99.5th pct |
| D2 count distance | the *mix* of events is unusual vs. the nearest normal training unit (kNN cosine) | leave-one-out 99.5th pct |
| D3 spike | volume or error-count spike (robust z on log counts) + error-rate spike | max(3.5, train 99.5th pct) |
| D5 IsolationForest | multivariate outliers | train 99.5th pct |
| LightGBM (HDFS, BGL) | learned from labels | best F1 on validation |

**Severity.** Labelled data: noisy-OR of each flagging detector's validation precision (≥0.8 High, ≥0.4 Medium).
Unlabelled: 2+ detectors or an error spike = High.

---

## 5. Results (real numbers – say "synthetic" for the 4 unlabelled datasets)
| Dataset | How measured | Result | Per injected type (unlabelled) |
|---|---|---|---|
| hdfs (labelled) | 115,013 test sessions, 1.46% anomalous | LightGBM P 0.9988 · R 0.9946 · **F1 0.9967** · MCC 0.9967 · PR-AUC 0.9982; any detector F1 0.9699 | — |
| bgl (labelled) | 17,736 test units (midplane × 30 min), 21.84% anomalous | LightGBM P 0.381 · R 0.9688 · **F1 0.5469** · MCC 0.4398; Medium-and-up alerts F1 0.5466 · MCC 0.4396; any detector F1 0.4257 | — |
| windows | SYNTHETIC injection, 100 test units, 50 per type | mean detection **0.51** · false-positive rate 0.13 | error burst 1.0 · new event 1.0 · volume spike 0.02 · mix shift 0.02 |
| healthapp | SYNTHETIC injection, 460 test units, 50 per type | mean detection **0.775** · false-positive rate 0.037 | error burst 1.0 · new event 1.0 · volume spike 0.1 · mix shift 1.0 |
| openssh | SYNTHETIC injection, 876 test units, 50 per type | mean detection **0.91** · false-positive rate 0.0263 | error burst 1.0 · new event 1.0 · volume spike 0.64 · mix shift 1.0 |
| proxifier | SYNTHETIC injection, 172 test units, 46 per type | mean detection **0.7663** · false-positive rate 0.7326 | error burst 1.0 · new event 1.0 · volume spike 0.0652 · mix shift 1.0 |

False-positive rate = share of untouched test units that got flagged. Unlabelled rows are **SYNTHETIC** injections (always say so). Runs: `m2-final` (all 6), `m2-final-bgl` (BGL re-run after restoring its new-event-type definition).

**How to explain the weak spots honestly**
- **Windows**: 2M lines fall in 172 active minutes, so the logs are very bursty. Volume spikes and mix shifts hide
  inside normal bursts; new event types and error bursts are caught 100%.
- **Proxifier**: training covers 16 hours, test covers ~3 months, so the normal behaviour drifts. That is why
  the false-positive rate on untouched test windows is high. The Critic's drift rule reports this instead of hiding it.
- **BGL**: the labels mark whole 30-min windows; many alerts are hardware noise. LightGBM + new-event-type
  detection carry most of the signal.

---

## 6. Dashboard: the 5-minute demo script
Start: check Ollama is up (`ollama list` shows `llama3.2`), then

```powershell
cd D:\bosch\logpulse; .venv\Scripts\python.exe -m streamlit run logpulse/ui/app.py
```
Open http://127.0.0.1:8501. Sidebar shows the LLM (`ollama:llama3.2`) and the models.

| Time | Page | Click / show | Say |
|---|---|---|---|
| 0:00–0:45 | **1 · Workflow** | the diagram, then the component table, then the per-dataset cards | "Blue = agents decide, orange = tools compute, green = code gates. Each component's input and output is in this table. One frozen bundle per system." |
| 0:45–1:45 | **2 · Dataset findings** | pick BGL → *Show findings* → tabs Exploration → Error spikes → Early-warning signals → Agent investigation → Evaluation | "This is Milestone 2: patterns, error spikes, early-warning signals with evidence lines, and what the agent decided for each anomaly." |
| 1:45–3:30 | **3 · Try 10 logs** | pick a dataset (or auto-detect), "lines from a window our detectors flagged", *Run the agents* | walk the stages (below), end on the **ANOMALY / NORMAL** banner and the per-line categories. Then run "quiet training window" → NORMAL |
| 3:30–4:15 | **4 · Anomaly explorer** | top anomaly → detectors, SHAP bars, raw lines | "Every flag has the raw lines and the features that drove it." |
| 4:15–5:00 | **5 · Agent trace** | run `m2-final`, dataset `openssh` → node path (look for the red *revise* edge), Parser agent section, tool calls, checkpoints | "This is the real path the graph took, what every node produced up to the anomalies, the Critic sending round 1 back, and the checkpoints we can resume from." |

### The 10-log demo, stage by stage (what each stage shows)
| Stage | Input | Output |
|---|---|---|
| 0 Raw | the 10 raw lines | — |
| 1 Orchestrator agent | 10 lines + how many lines each saved layout can split | which system (LLM choice, rejected by code if that layout can't parse the lines) |
| 2 Parser agent | raw lines | ts / component / level / message per line (+ optional LLM layout proposal, shown but not adopted) |
| 3 Drain3 | messages | event type, category, NEW or known |
| 4 Detectors | event counts of the 10 lines as one unit | score vs threshold per detector → models' severity |
| 5 Log Analysis agent | comparison with the training baseline | proposed verdict + one-sentence reason (LLM) |
| 6 Critic | the proposal + facts | accepted / rejected (rejected → the agent retries once) |
| 7 Code gate | the reason text | pass, or **blocked** (a number or claim not in the facts) → rules text |
| Result | — | **ANOMALY / NORMAL**, severity, which detectors fired, every line categorised (error / new event type / warning-type / normal / unparsed) + counts |

Nice moment to point at: the gate sometimes **blocks** the LLM (e.g. it claimed "new event types" when Drain3
found 0) and replaces its sentence with the rules text. That is the guardrail working live.

The first click takes ~30 s (llama3.2 on CPU/GPU locally). Pre-run once before the judges arrive.

---

## 7. Likely judge questions – short answers
- **Where is the agentic part?** The Log Analysis agent runs a tool-calling loop: it chooses which anomalies to open,
  calls baseline/log-line/SHAP tools, proposes a verdict; the Critic sends unsupported proposals back. The Orchestrator
  plans which detectors run. All of it is a LangGraph graph with checkpoints (page 5).
- **Why not let the LLM read every line?** Millions of lines; slow, non-deterministic, and an LLM has no notion of
  "normal" for this system. Drain3 + detectors do that cheaply; the LLM reasons over the facts they produce.
- **How do you stop hallucinations?** The LLM never produces a number; the gate checks every number and key claims
  against the facts JSON; the Critic rejects verdicts the facts don't support; rules fallback if the LLM fails.
- **Why llama3.2 and not GPT/Gemini?** Local, free, private (log data stays on the machine), reproducible. Swapping is one
  line in `.env` (`LLM_MODEL=google_genai:<model>`).
- **Why two ML models (IsolationForest + LightGBM)?** IsolationForest needs no labels (works on all 6). LightGBM only
  where labels exist (HDFS/BGL) and is the strongest there. The agent can't replace them: it reasons over their output.
- **How do you evaluate without labels?** We inject synthetic anomalies (error burst, new event, volume spike, mix shift)
  into untouched test windows and measure the detection rate, plus the false-positive rate on clean test windows.
- **Is it reproducible?** Fixed Drain3 config, seed 42, frozen thresholds, temperature 0 + seed; rerun diff = 0 rows.
- **What if it crashes mid-run?** Rerun with the same `--thread` id: LangGraph resumes from the last finished node.
- **Early warning?** Page 2 → *Early-warning signals*: event types that rise inside flagged units before error bursts,
  with the evidence lines. Prediction with lead time is Day 2 (Milestone 3).

---

## 8. Milestone 2 checklist → where to show it
| Requirement (problem statement) | Where in the demo |
|---|---|
| Log Analysis Agent | Page 3 stage 5, page 2 *Agent investigation*, page 5 tool calls |
| Detect unusual patterns | D1/D2/D5 (page 3 stage 4, page 4) |
| Detect error spikes | D3 + error-rate z (page 2 *Error spikes & anomalies*) |
| Early-warning signals with evidence | page 2 *Early-warning signals* (raw lines + line numbers) |
| Evaluation | page 2 *Evaluation* (P/R/F1/MCC labelled; synthetic detection rate unlabelled) |
| How we explored the logs (Day 1 checkpoint) | page 2 *Exploration*: format, components, levels, event types, time range |

---

## 9. Run it yourself
```powershell
cd D:\bosch\logpulse
.venv\Scripts\python.exe -m logpulse.cli run --dataset all --thread my-run
```
Full run on all 6 datasets takes about 15 minutes with the LLM on. Trace: `runs/my-run.jsonl`.
No Ollama? Leave `LLM_MODEL` empty in `.env` and everything runs on the rules path.
