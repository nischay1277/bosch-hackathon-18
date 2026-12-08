"""Walkthrough for the team: push real OpenSSH logs through every step of LogPulse and print what each step did.

    python -m logpulse.eval.walkthrough            # local LLM (about 3 min)
    python -m logpulse.eval.walkthrough --rules    # no LLM (about 15 s)

Read-only for the demo: run index -> runs/eval_threads.jsonl, decisions -> runs/walkthrough_decisions.jsonl
(the demo's incident list and approval inbox stay clean). Output: printed, and artifacts/walkthrough.json.
"""
import json
import os
import sys
import time

sys.stdout.reconfigure(encoding="utf-8")         # arrows and names print on Windows
if "--rules" in sys.argv:                       # no LLM: set before config loads .env
    os.environ["LLM_MODEL"] = os.environ["LLM_MODEL_REASONING"] = ""

from logpulse.common import config  # noqa: E402

os.environ.setdefault("LOGPULSE_RUN_INDEX", str(config.RUNS_DIR / "eval_threads.jsonl"))

from logpulse.agents import chat, incident, live, runbooks  # noqa: E402
from logpulse.mcp.client import client  # noqa: E402
from logpulse.mcp.server import run_tool  # noqa: E402

DATASET, ALERT = "openssh", "A-bd751967d5c3e51c"      # the demo alert: 12 Dec 04:25, 602 error lines
runbooks.DECISIONS = config.RUNS_DIR / "walkthrough_decisions.jsonl"
OUT = {}


def show(title, obj, width=700):
    text = obj if isinstance(obj, str) else json.dumps(obj, default=str, ensure_ascii=False)
    print(f"\n### {title}\n{text[:width]}{' ...' if len(text) > width else ''}")


def steps(res):
    return [f"{s.get('agent', s.get('name'))} [{s.get('decided_by', s.get('by'))}]: {s['summary']}" for s in res["steps"]]


def main(use_llm=True):
    t_all = time.perf_counter()
    samples = json.loads((config.ARTIFACTS_DIR / "demo_samples.json").read_text(encoding="utf-8"))[DATASET]

    # 1. Ten raw lines, system not told: Orchestrator -> Parser -> Drain3 -> detectors -> Log Analysis -> Critic -> gate
    lines = samples["normal"][:10]
    show("1a. Ten raw OpenSSH lines (first 3)", "\n".join(lines[:3]))
    res = live.run_live(lines, None)
    OUT["live_normal"] = {"dataset": res["dataset"], "final": res["final_severity"], "steps": steps(res)}
    show("1b. Agents on normal lines", "\n".join(steps(res)), 2500)
    bad, note = live.inject(lines, DATASET, "error_burst")
    res2 = live.run_live(bad, DATASET)
    OUT["live_injected"] = {"note": note, "final": res2["final_severity"], "verdict": res2["verdict"], "steps": steps(res2)}
    show(f"1c. Same lines with an injected error burst ({note})", "\n".join(steps(res2)), 2500)

    # 2. The data plane behind a real alert, through the same tools the MCP server exposes
    for name, args in (("profile", {}), ("detect", {"limit": 2}), ("explain", {"anomaly_id": ALERT}),
                       ("get_evidence", {"id": ALERT}), ("causal_graph", {"anomaly_id": ALERT}), ("predict", {}),
                       ("search_runbooks", {"query": "failed password authentication"})):
        r = run_tool(name, {"dataset": DATASET, **args})
        OUT[f"tool_{name}"] = r
        show(f"2. tool {name}", r)

    # 3. The incident team on the alert: Timeline -> Correlation -> Critic -> Prediction -> Route -> Advisor -> approval
    t0 = time.perf_counter()
    tid, state, waiting = incident.start_incident(DATASET, ALERT, use_llm=use_llm)
    OUT["incident"] = {"thread": tid, "seconds": round(time.perf_counter() - t0, 1), "waiting_for_human": waiting,
                       "steps": steps(state), "proposals": [{k: p.get(k) for k in ("action_id", "action", "confidence", "impact")}
                                                            for p in state.get("proposals", [])]}
    show(f"3a. Incident agents ({OUT['incident']['seconds']} s, waiting for a human: {waiting})", "\n".join(steps(state)), 4000)
    show("3b. Proposed actions", OUT["incident"]["proposals"], 1500)
    if waiting and state.get("proposals"):
        props = state["proposals"]
        decisions = {props[0]["action_id"]: {"decision": "reject", "note": "walkthrough: shared NAT, would block customers"}}
        if len(props) > 1:
            decisions[props[1]["action_id"]] = {"decision": "approve", "note": "walkthrough"}
        after = incident.resume_incident(tid, decisions)
        OUT["approval"] = after["steps"][-1]["summary"]
        show("3c. After the human decides", OUT["approval"])

    # 4. Chat: a question in plain English about the same alert
    q = f"Why did the login server alert {ALERT} happen, and what should we do?"
    a = chat.ask(q, use_llm=use_llm)
    OUT["chat"] = {k: a[k] for k in ("question", "answer", "evidence_ids", "answer_by", "tools_chosen_by", "gate", "calls")}
    show("4. Chat", OUT["chat"], 2000)

    # 5. MCP: the same tools over the protocol, as another agent or an IDE would call them
    mc = client()
    names = [t["name"] for t in mc.tools()]
    risk = mc.call("risk_overview", {})
    OUT["mcp"] = {"tools": names, "risk_overview": risk}
    show(f"5. MCP server: {len(names)} tools", {"tools": names, "risk_overview": risk}, 900)

    OUT["seconds_total"] = round(time.perf_counter() - t_all, 1)
    (config.ARTIFACTS_DIR / "walkthrough.json").write_text(json.dumps(OUT, default=str, indent=1), encoding="utf-8")
    print(f"\nDone in {OUT['seconds_total']} s -> artifacts/walkthrough.json")


if __name__ == "__main__":
    main(use_llm="--rules" not in sys.argv)
