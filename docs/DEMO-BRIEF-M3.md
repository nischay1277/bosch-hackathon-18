# LogPulse – Team brief for Milestone 3 (correlate, predict, recommend)

Read with `docs/ARCHITECTURE-V3.md` (diagram + every decision with its number).

## 1. The 30-second pitch (agentic AI first)

"LogPulse turns raw logs from six systems into incidents. Then a team of agents works each incident the way an
on-call engineer would. The **Correlation agent** decides which event pairs might explain it and tests them. The
**Prediction agent** reads a validated risk model and says what to watch for next. The **Advisor agent** searches
runbooks and proposes actions, and a **human approves** every one. A **Critic** checks every agent output against the
tool results, and the LLM never produces a number. We measured where agents help and where they don't: where the
agent hurt (lowering alert severity), we took that power away."

## 2. Demo script (about 4 minutes, simple view: "Technical detail" off)

The dashboard opens in a simple view written for a business reader. Keep it that way for the story; switch
**Technical detail** on (top right) only when a technical judge asks "how?".

1. **Overview**: read the headline sentence ("2 of 6 systems need attention ..."). Point at the cards: each system's
   status is a word, and each card says how its forecast was measured (tested on real incidents, or an estimate).
   Click **Investigate an alert**.
2. **Investigate an alert**: system *OpenSSH · login server*, alert *12 Dec 2000, 04:25 · 602 error messages, far
   more than usual* (preselected). Click **Investigate this alert**. About a minute with qwen2.5:7b; the status box
   shows each agent finishing, and the Checker's verdicts.
3. The progress row shows the three agents done and **Your turn**. Read the four boxes: **What happened** (which
   messages, how many vs expected) → **How it unfolded** (e.g. "Failed Login Attempt came first; Authentication Failure
   followed about 1 min later, 3.95× more often than chance") → **What to expect next** → **What we recommend**.
4. Click **Check this forecast against what really happened**: "the agents never saw this part of the log".
5. The Advisor picks up to 3 of the 4 runbook actions, so the list can differ between runs. **Reject** one with a note
   (if "Block the top offending source IPs" is listed: "shared NAT, would block customers"). **Approve**
   "Disable password login". Click **Send my decisions**.
6. Click **Investigate this alert** again: the rejected action is now under "Not suggested again", with your note.
   "It learns from the operator without retraining: the feedback memory is an append-only decision log."
7. For a technical judge: switch **Technical detail** on. The same screen now shows the agent graph, every step's
   input and output, the Granger + lift tests, what the Critic rejected and why, and the evidence ids.
8. **Ask LogPulse**: "Someone keeps guessing passwords on our servers. How do we stop it?" The agent picks the
   tools from plain business words (fixed rules miss most of these: see the eval tab).
9. **Investigate an alert → How well does it work?**: the BGL forecast tiles, "Did the agents' forecasts come
   true?", "Does the assistant pick the right check?".
10. Optional: **Autopilot (on call)** → **Start autopilot**: LogPulse decides by itself which alerts to investigate,
    groups repeats, and fills the approval inbox. Optional: **How it works** (Technical detail on) → MCP server table.

Backup if the LLM is slow: Technical detail on, untick **LLM agents**. Every step runs on its rules path in about
2 s, and the page says "rules".

## 3. Numbers to quote (all measured; say "synthetic" / "not validated" where it says so)

| What | Number | How measured |
|---|---|---|
| BGL risk, next 60 min | PR-AUC 0.21 vs base 0.137; 34 of 123 alert onsets warned, median lead 50 min | chronological test split, model chosen on validation |
| Agent triage downgrades | removed 2 of 15 real anomalies to drop 1 of 45 false alarms → **disabled** (human review) | 60 BGL test alerts with real labels |
| Correlation agent | OpenSSH: supported event chain in **6 of 6** incidents (fixed rule: 4 of 6); links kept 18/24 vs 13/24 | 6 High test incidents per system, `eval/incident_eval.py` |
| Prediction agent | watched events really came vs chance: Proxifier **93% vs 2%** (rules 72%), OpenSSH 60% vs 28%, HealthApp 80% vs 24%; BGL 0 on both paths (say it) | same eval |
| Model choice | qwen2.5:7b: 3 Critic fixes on 24 incidents; llama3.2: 13 fixes but 2.5–4× faster → 7B for reasoning, 3B fallback | same eval, both models |
| Chat agent routing | Routes 21/22 questions to the right tool with qwen2.5:7b (named 8/8, plain-English 8/8, held-out 5/6) vs 18/22 rules-only; 0 made-up ids reached a tool; 21/21 LLM answers passed the number gate; median 23.7 s | `eval/chat_eval.py` |
| MCP server | 9 tools; agent answers through MCP identical to in-process; 21 tests pass | `tests/test_mcp_server.py` |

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
* **Why two models?** llama3.2 (3B) for fast single steps; qwen2.5:7b for multi-step agents: on 24 incidents the
  3B model needed 13 Critic fixes, the 7B model 3. Both run locally, so no log text leaves the laptop.
* **What is the MCP server for?** Any MCP client (another agent, an IDE assistant) can use the same tools: risk, anomalies, evidence, lagged links, runbooks. It is read-only, masks IPs, and has no approve tool, so the human stays in the loop. Our own Orchestrator can run through it (`LOGPULSE_TOOLS=mcp`).
* **Why does the dashboard look so simple?** It is written for whoever is on call or in charge, not only for engineers. Every sentence is built by code from the tool results. "Technical detail" shows everything behind it.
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
