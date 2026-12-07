# LogPulse – Team brief for Milestone 3 (correlate, predict, recommend)

Read with `docs/ARCHITECTURE-V3.md` (diagram + every decision with its number).

## 1. The 30-second pitch (agentic AI first)

"LogPulse turns raw logs from six systems into incidents. Then a team of agents works each incident the way an
on-call engineer would. The **Correlation agent** decides which event pairs might explain it and tests them. The
**Prediction agent** reads a validated risk model and says what to watch for next. The **Advisor agent** searches
runbooks and proposes actions, and a **human approves** every one. A **Critic** checks every agent output against the
tool results, and the LLM never produces a number. We measured where agents help and where they don't: where the
agent hurt (lowering alert severity), we took that power away."

## 2. Demo script (dashboard page 6 · Incident response)

1. **System** `openssh`, incident `A-bd751967d5c3e51c` (High, 2000-12-12 03:25). Keep **LLM agents** ticked. Click **Run**.
   About 30 s with qwen2.5:7b (rules path about 2 s if Ollama is down: untick the box).
2. **"What each agent did"**: open the Correlation agent step. Show which pairs it chose, then the Critic step:
   how many links it kept and why it rejected the others (time order, p-value, lift). Say: "the agent chooses the
   hypotheses; a statistical test decides; the Critic enforces the rule."
3. **Event chain**: solid arrows = accepted "A precedes and predicts B" (lag, lift). Dashed = rejected. "Not proof of cause."
4. **Prediction**: risk band (OpenSSH: *unsupervised, not validated*; switch to BGL to show a validated one).
   Show the watch list. Click **Reveal what happened next**: the agents never saw logs after the incident, and the
   table shows whether each watched event really came, beside its base rate.
5. **Advisor**: summary + actions with confidence (computed by code), runbook, matched signals, evidence IDs.
   **Reject** one action with a note ("shared NAT, blocks customers"). Approve another. **Submit**.
6. **Run the same incident again**: the rejected action is now **withheld**, with your note shown. "It learns from the
   operator without retraining: the feedback memory is an append-only decision log."
7. **Ask LogPulse** tab: "Which system is most at risk right now?" Open "Tool calls" to show which tools the agent
   chose, the Critic's refusals, and the gate result.
8. **How well does it work?** tab: rules vs LLM table, and the BGL risk predictor (PR-AUC vs base rate, onsets
   warned, lead time).

Backup if the LLM is slow: untick **LLM agents**. Every step runs on its rules path, and the page says "rules".

## 3. Numbers to quote (all measured; say "synthetic" / "not validated" where it says so)

| What | Number | How measured |
|---|---|---|
| BGL risk, next 60 min | PR-AUC 0.21 vs base 0.137; 34 of 123 alert onsets warned, median lead 50 min | chronological test split, model chosen on validation |
| Agent triage downgrades | removed 2 of 15 real anomalies to drop 1 of 45 false alarms → **disabled** (human review) | 60 BGL test alerts with real labels |
| Incident graph | see page 6 → "How well does it work?" (`artifacts/incident_eval_*.json`) | 6 High test incidents per system, rules vs LLM |

## 4. Likely judge questions

* **Why agents and not a script?** A script is used wherever the steps are fixed (plan, detector choice, risk model,
  statistics). Agents are used where the next step depends on what was found: which hypotheses to test, what to
  watch, which runbook fits, which tools answer a question.
* **Can the LLM invent numbers or actions?** No. The gate rejects any number that is not in the tool results.
  Actions must come from retrieved runbooks. Anomaly IDs must have been seen. Risk words must match the risk tool.
* **Can it break production?** Nothing executes. Every action is a proposal that waits at a LangGraph interrupt
  for a human. Every decision is logged append-only.
* **Is the prediction real?** On BGL (real labels), yes, but modest: about 1.5× better than the base rate. We show
  what failed too (per-midplane, precursors, HDFS early warning), with scripts in `eval/predict_framings/`.
* **Why two models?** llama3.2 (3B) for fast single steps; qwen2.5:7b for multi-step agents, where the 3B model
  made more invalid proposals. Both run locally, so no log text leaves the laptop.
* **What if Ollama crashes?** Every agent has a rules path. The graph state is checkpointed in SQLite, so a run can resume.

## 5. Run it

```powershell
.venv\Scripts\streamlit run logpulse/ui/app.py --server.address 127.0.0.1
```
```powershell
.venv\Scripts\python -m logpulse.eval.incident_eval --n 6
```
```powershell
.venv\Scripts\python -m pytest -q tests
```
