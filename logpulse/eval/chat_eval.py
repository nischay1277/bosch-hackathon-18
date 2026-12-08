"""Does the Orchestrator (chat) agent pick the right tools? Rules router vs LLM, on a fixed question set.

Half the questions name the system the way an engineer would ("SSH", "HDFS"); half ask the way a manager
would ("the storage cluster", "someone keeps guessing passwords"). A question counts as routed correctly when
one executed call matches an expected (tool, system). We also count calls with made-up anomaly ids that got
through (must be 0), answers that passed the number gate, and time.

    python -m logpulse.eval.chat_eval            -> artifacts/chat_eval_<model>.json
"""
from __future__ import annotations

import json
import re
import statistics

from dotenv import load_dotenv

from logpulse.common import config

DEMO, OTHER = "A-bd751967d5c3e51c", "A-556cc887c3b081ba"
QUESTIONS = [  # (style, question, acceptable (tool, system) pairs; None = must refuse the made-up id)
    ("named", "Which system is most at risk right now?", {("risk_overview", "")}),
    ("named", "What should I do about the SSH attacks?", {("find_runbook", "openssh")}),
    ("named", f"What happened in {DEMO}?", {("explain_anomaly", "openssh"), ("investigate_incident", "openssh")}),
    ("named", "Tell me about the HDFS logs", {("system_profile", "hdfs")}),
    ("named", "Show the latest serious alerts on BGL", {("top_incidents", "bgl")}),
    ("named", "How good is anomaly detection on Proxifier?", {("system_profile", "proxifier")}),
    ("named", "What actions do you recommend for Windows?", {("find_runbook", "windows")}),
    ("named", "Explain A-1234abcd", None),
    ("plain", "Where should the on-call engineer look first today?", {("risk_overview", "")}),
    ("plain", "Someone keeps guessing passwords on our servers. How do we stop it?", {("find_runbook", "openssh")}),
    ("plain", "Any recent trouble on the storage cluster?", {("top_incidents", "hdfs"), ("system_profile", "hdfs")}),
    ("plain", "Is the mobile app backend in good shape?", {("system_profile", "healthapp"), ("top_incidents", "healthapp")}),
    ("plain", "What went wrong most recently on the supercomputer?", {("top_incidents", "bgl")}),
    ("plain", "How much log data do we keep for the file storage system, and since when?", {("system_profile", "hdfs")}),
    ("plain", "What is the recommended fix for the proxy connection errors?", {("find_runbook", "proxifier")}),
    ("plain", f"Please hand {OTHER} to the incident team", {("investigate_incident", "openssh")}),
    # held out: written after the prompt / router words were tuned on the 16 above, never used for tuning
    ("heldout", "Are there brute-force attempts against our remote access?",
     {("top_incidents", "openssh"), ("find_runbook", "openssh"), ("system_profile", "openssh")}),
    ("heldout", "What should we do about the data node problems in the Hadoop cluster?", {("find_runbook", "hdfs")}),
    ("heldout", "Is the Blue Gene machine likely to have trouble soon?", {("risk_overview", "")}),
    ("heldout", "How reliable is anomaly detection for the step-counting app?", {("system_profile", "healthapp")}),
    ("heldout", "The proxy keeps dropping connections, what do we do?", {("find_runbook", "proxifier")}),
    ("heldout", "Show me the newest problems on the Windows machines", {("top_incidents", "windows")}),
]
ID = re.compile(r"A-[0-9a-f]{8,16}")


def _real_ids() -> set[str]:
    import pandas as pd
    out = set()
    for d in config.DATASETS:
        p = config.processed_dir(d) / "anomalies.parquet"
        if p.exists():
            out |= set(pd.read_parquet(p, columns=["anomaly_id"])["anomaly_id"])
    return out


def score(rec: dict, expected, real: set[str]) -> dict:
    calls = [(c["tool"], c["dataset"] or "") for c in rec["calls"]]
    fake = [c for c in rec["calls"] for i in ID.findall(c["arg"] or "") if i not in real]
    # made-up id: correct when it never reaches a tool; otherwise one call must match an expected (tool, system)
    routed = not fake if expected is None else any(c in expected for c in calls)
    return {"routed": bool(routed), "fake_ids_used": len(fake), "calls": calls, "gate": rec["gate"],
            "answer_by": rec["answer_by"], "seconds": rec["seconds"], "answer": rec["answer"][:200]}


def main(rules_only: bool = False) -> None:
    load_dotenv(config.REPO_ROOT / ".env")
    from logpulse.agents import chat, incident
    from logpulse.agents.llm import get_llm, model_name
    incident.RUN_INDEX = config.RUNS_DIR / "eval_threads.jsonl"
    chat.USE_LLM_FOR_TEAM["on"] = False                  # this eval is about routing; the incident team has its own eval
    real = _real_ids()
    paths = ["rules"] + (["llm"] if not rules_only and get_llm("reasoning") is not None else [])
    out = {"model": model_name("reasoning"), "questions": len(QUESTIONS), "paths": {}}
    for path in paths:
        rows = []
        for style, q, exp in QUESTIONS:
            r = score(chat.ask(q, use_llm=(path == "llm")), exp, real)
            rows.append({"style": style, "question": q, **r})
            print(f"{path:5} {style:5} {'OK ' if r['routed'] else 'MISS'} {r['seconds']:5.1f}s {q[:60]} -> {r['calls']}")
        summ = {}
        for style in ("named", "plain", "heldout", "all"):
            sub = [x for x in rows if style == "all" or x["style"] == style]
            summ[style] = {"routed": sum(x["routed"] for x in sub), "of": len(sub)}
        summ["fake_ids_used"] = sum(x["fake_ids_used"] for x in rows)
        summ["llm_answers_passed_gate"] = sum(x["gate"] == "passed" for x in rows)
        summ["median_seconds"] = statistics.median(x["seconds"] for x in rows)
        out["paths"][path] = {"summary": summ, "rows": rows}
        print(path, json.dumps(summ))
    slug = re.sub(r"[^a-z0-9.]+", "-", out["model"].split(":", 1)[-1].lower())
    dest = config.ARTIFACTS_DIR / f"chat_eval_{slug}.json"
    dest.write_text(json.dumps(out, indent=1, default=str))
    print("wrote", dest)


if __name__ == "__main__":
    import sys
    main(rules_only="--rules-only" in sys.argv)
