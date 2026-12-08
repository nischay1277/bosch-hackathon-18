"""Ask LogPulse: a question -> the agent chooses tools (up to 3 calls) -> a grounded answer with evidence IDs.

Why an agent here: which tools to call depends on the question and on what the first tool returned.
Guardrails: tools are read-only; every number in the answer must be in the tool results (code gate) or the
answer is rebuilt from the tool results; evidence IDs must come from the tool results; rules router without an LLM.
"""
from __future__ import annotations

import json
import os
import re
import time

import pandas as pd
from pydantic import BaseModel, Field

from logpulse.agents.llm import get_llm, model_name
from logpulse.agents.runbooks import search_runbooks
from logpulse.agents.tools import mask_for_llm
from logpulse.agents.validator import check_numbers
from logpulse.common import config
from logpulse.detect.predict import risk_now
from logpulse.xai.timeline import incident_timeline

SYSTEMS = ["hdfs", "bgl", "openssh", "proxifier", "healthapp", "windows"]
SYSTEM_NOTES = {"openssh": "SSH login server: logins, passwords, authentication, brute-force attacks",
                "hdfs": "Hadoop storage cluster: file storage, data blocks, data nodes",
                "bgl": "Blue Gene/L supercomputer: compute nodes, hardware, kernel",
                "proxifier": "network proxy: proxy connections",
                "healthapp": "mobile health app backend: step counting, app sync",
                "windows": "Windows servers: updates, CBS component servicing"}
MAX_CALLS = 3


def _json(p):
    return json.loads(p.read_text()) if p.exists() else {}


# ---------- read-only tools ----------
def risk_overview(dataset: str = "", arg: str = "") -> dict:
    rows = []
    for d in SYSTEMS:
        an = pd.read_parquet(config.processed_dir(d) / "anomalies.parquet", columns=["severity", "start"])
        last = an["start"].max()
        recent = an[an["start"] >= last - pd.Timedelta(days=1)]
        r = risk_now(d) if d != "hdfs" else {"available": False, "reason": "sessions: no time-to-failure risk"}
        days = max((last - an["start"].min()).total_seconds() / 86400, 1.0)
        per_day = (an["severity"] == "High").sum() / days
        rows.append({"system": d, "risk_band_now": r.get("band", "n/a"), "risk_kind": r.get("kind", r.get("reason")),
                     "high_anomalies_last_day_of_log": int((recent["severity"] == "High").sum()),
                     "high_per_day_usual": round(float(per_day), 1),
                     "vs_usual": round(float((recent["severity"] == "High").sum() / per_day), 2) if per_day else None})
    order = {"Incident now": 0, "High": 1, "Medium": 2, "Low": 3}
    rows.sort(key=lambda x: (order.get(x["risk_band_now"], 4), -(x["vs_usual"] or 0)))
    return {"systems": rows, "most_at_risk": rows[0]["system"],
            "note": "ranked by risk band, then High anomalies in the last day vs that system's usual day; "
                    "risk is validated only on BGL (real labels), other systems use an unsupervised trend"}


def top_incidents(dataset: str, arg: str = "", limit: int = 5) -> dict:
    an = pd.read_parquet(config.processed_dir(dataset) / "anomalies.parquet")
    hi = an[an["severity"] == "High"].sort_values("start").tail(limit)
    return {"system": dataset, "latest_high": [{"anomaly_id": r.anomaly_id, "start": str(r.start), "reason": str(r.reason)[:160],
                                                "evidence_ids": list(r.evidence_ids)[:3]} for r in hi.itertuples()]}


def explain_anomaly(dataset: str, arg: str) -> dict:
    tl = incident_timeline(dataset, arg.strip())
    return {"system": dataset, "anomaly": {k: tl["anomaly"][k] for k in ("anomaly_id", "start", "end", "severity", "reason", "evidence_ids")},
            "events": [{k: e[k] for k in ("event_id", "name", "first_seen", "during", "expected_during", "errors")} for e in tl["events"][:6]]}


def find_runbook(dataset: str, arg: str) -> dict:
    r, q = search_runbooks(arg or dataset, dataset), arg
    if r["abstain"]:                            # the question's words match nothing: use what the logs show
        an = pd.read_parquet(config.processed_dir(dataset) / "anomalies.parquet", columns=["anomaly_id", "severity", "start"])
        hi = an[an["severity"] == "High"].sort_values("start")
        if len(hi):
            q = " ".join(e["name"] for e in incident_timeline(dataset, hi.iloc[-1]["anomaly_id"])["events"][:5])
            r = search_runbooks(q, dataset)
    return {"system": dataset, "query": q, "abstain": r["abstain"],
            "runbooks": [{"runbook_id": x["runbook_id"], "title": x["title"], "score": x["score"],
                          "actions": [f"{a['action_id']}: {a['action']}" for a in x["actions"]]} for x in r["results"][:2]]}


def system_profile(dataset: str, arg: str = "") -> dict:
    p, e = _json(config.processed_dir(dataset) / "profile.json"), _json(config.artifacts_dir(dataset) / "evaluation.json")
    out = {"system": dataset, "events": p.get("events"), "time_from": p.get("time_from"), "time_to": p.get("time_to"),
           "labelled": p.get("labelled")}
    if e.get("kind") == "labelled":
        lg = (e.get("detectors") or {}).get("LGBM") or e.get("ensemble_any") or {}
        out["test_f1_real_labels"] = lg.get("f1")
    elif e:
        out["synthetic_detection_rate"] = e.get("mean_detection_rate")
        out["synthetic_false_positive_rate"] = e.get("false_positive_rate")
    return out


USE_LLM_FOR_TEAM = {"on": True}


def investigate_incident(dataset: str, arg: str) -> dict:
    """Delegate to the incident team (Correlation -> Prediction -> Advisor). Actions wait for a human."""
    from logpulse.agents.incident import start_incident
    tid, st, waiting = start_incident(dataset, arg.strip(), use_llm=USE_LLM_FOR_TEAM["on"])
    return {"system": dataset, "anomaly_id": arg.strip(), "thread_id": tid,
            "chain": [f"{l['cause_name']} precedes and predicts {l['effect_name']} (lag {l['lag_min']} min, lift {l['lift']})"
                      for l in st.get("chain", [])],
            "risk_band": st.get("risk", {}).get("band", "n/a"), "escalate": st.get("escalate"),
            "watch_for": [f"{w['event_id']} {w['name']} within {w['within_min']} min" for w in st.get("watch", [])],
            "proposed_actions": [f"{p['action_id']}: {p['action']} (confidence {p['confidence']})" for p in st.get("proposals", [])],
            "withheld": [f"{w['action_id']}: {w['why_withheld']}" for w in st.get("withheld", [])],
            "advisor_summary": st.get("summary", ""), "waiting_for_human": waiting,
            "evidence_ids": st["timeline"]["anomaly"]["evidence_ids"][:3],
            "agents": [f"{x['name']} ({x['by']})" for x in st["steps"] if x["kind"] == "agent"]}


TOOLS = {"risk_overview": (risk_overview, "risk band per system now + recent High anomalies (no dataset needed)"),
         "top_incidents": (top_incidents, "latest High anomalies of one system with evidence ids"),
         "explain_anomaly": (explain_anomaly, "what happened in one anomaly (arg = an anomaly id copied from the question or from earlier results)"),
         "find_runbook": (find_runbook, "recommended actions from the runbooks; use it for 'what should I do', "
                                        "'how do we stop / fix' questions (arg = short description of the problem)"),
         "system_profile": (system_profile, "size, time range and detection quality of one system"),
         "investigate_incident": (investigate_incident, "hand one anomaly to the incident team (correlation, prediction, "
                                  "recommended actions); arg = an anomaly id copied from the question or earlier results")}


class Next(BaseModel):
    tool: str = Field(description="a tool name from the list, or 'answer' when the results are enough")
    dataset: str = Field(default="", description="one of hdfs, bgl, openssh, proxifier, healthapp, windows")
    arg: str = Field(default="", description="anomaly id or search text, if the tool needs it")


class Answer(BaseModel):
    text: str = Field(description="3 sentences at most; only numbers that appear in the tool results")
    evidence_ids: list[str] = Field(default_factory=list, description="anomaly or evidence ids from the tool results")


def _system_in(q: str) -> str:
    ql = q.lower()
    for d, words in {"openssh": ["ssh", "openssh", "login", "password", "authentication", "brute"],
                     "bgl": ["bgl", "blue gene", "bluegene", "supercomputer", "compute node"],
                     "hdfs": ["hdfs", "hadoop", "block", "storage"], "proxifier": ["proxifier", "proxy"],
                     "healthapp": ["healthapp", "health", "mobile app", "app backend"],
                     "windows": ["windows", "cbs", "update"]}.items():
        if any(w in ql for w in words):
            return d
    return ""


def _rule_plan(q: str) -> list[tuple[str, str, str]]:
    ql, d = q.lower(), _system_in(q)
    aid = re.search(r"A-[0-9a-f]{8,16}", q)
    if aid:
        d = d or next((s for s in SYSTEMS if (config.processed_dir(s) / "anomalies.parquet").exists()
                       and aid.group(0) in set(pd.read_parquet(config.processed_dir(s) / "anomalies.parquet",
                                                               columns=["anomaly_id"])["anomaly_id"])), "")
        if any(w in ql for w in ("investigate", "handle", "work on", "respond")):
            return [("investigate_incident", d, aid.group(0))]
        return [("explain_anomaly", d, aid.group(0))] + ([("find_runbook", d, "")] if "do" in ql else [])
    if "risk" in ql or (not d and ("worst" in ql or "most" in ql)):     # "most recently on BGL" is about BGL
        return [("risk_overview", "", "")]
    if any(w in ql for w in ("do", "fix", "action", "recommend")) and d:
        return [("top_incidents", d, ""), ("find_runbook", d, q)]
    if d:
        return [("system_profile", d, ""), ("top_incidents", d, "")]
    return [("risk_overview", "", "")]


def _system_of(anomaly_id: str) -> str:
    for d in SYSTEMS:
        ids = pd.read_parquet(config.processed_dir(d) / "anomalies.parquet", columns=["anomaly_id"])["anomaly_id"]
        if anomaly_id in set(ids):
            return d
    return ""


def _check_call(tool, ds, arg, question, obs) -> tuple[str, str]:
    """Critic for one tool call: anomaly ids must be real and already seen; the system is looked up by code."""
    if tool not in ("explain_anomaly", "investigate_incident"):
        return ds, ""
    seen = question + json.dumps([o["result"] for o in obs], default=str)
    m = re.search(r"A-[0-9a-f]{8,16}", arg or "")
    if not m or m.group(0) not in seen:
        return ds, f"rejected explain_anomaly('{arg}'): that id is not in the question or earlier results"
    real = _system_of(m.group(0))
    return (real, "") if real else (ds, f"rejected explain_anomaly('{arg}'): no such anomaly")


# Same tools through the MCP server (LOGPULSE_TOOLS=mcp): chat tool -> (MCP tool, arguments)
MCP_MAP = {"risk_overview": lambda ds, arg: ("risk_overview", {}),
           "top_incidents": lambda ds, arg: ("detect", {"dataset": ds, "limit": 5}),
           "explain_anomaly": lambda ds, arg: ("explain", {"dataset": ds, "anomaly_id": arg.strip()}),
           "find_runbook": lambda ds, arg: ("search_runbooks", {"dataset": ds, "query": arg or ds}),
           "system_profile": lambda ds, arg: ("profile", {"dataset": ds}),
           "investigate_incident": lambda ds, arg: ("investigate_incident", {"dataset": ds, "anomaly_id": arg.strip(),
                                                                            "use_llm": USE_LLM_FOR_TEAM["on"]})}


def _run(tool, ds, arg):
    try:
        if os.environ.get("LOGPULSE_TOOLS", "").lower() == "mcp":
            from logpulse.mcp.client import client
            name, args = MCP_MAP[tool](ds, arg)
            return client().call(name, args)
        return TOOLS[tool][0](ds, arg)
    except Exception as e:
        return {"error": f"{tool} failed: {str(e)[:120]}"}


def _ids(obj) -> set:
    s = json.dumps(obj, default=str)
    return set(re.findall(r"\b[AE]-[0-9a-f]{8,16}\b", s))


def _rules_answer(obs: list) -> str:
    parts = []
    for o in obs:
        r = o["result"]
        if o["tool"] == "risk_overview" and "systems" in r:
            top = r["systems"][0]
            parts.append(f"Most at risk: {top['system']} (risk band {top['risk_band_now']}, "
                         f"{top['high_anomalies_last_day_of_log']} High anomalies in its last day of logs vs "
                         f"{top['high_per_day_usual']} on a usual day).")
        elif o["tool"] == "top_incidents" and r.get("latest_high"):
            x = r["latest_high"][-1]
            parts.append(f"Latest High anomaly in {r['system']}: {x['anomaly_id']} at {x['start']}: {x['reason']}")
        elif o["tool"] == "explain_anomaly" and "anomaly" in r:
            ev = ", ".join(e["name"] for e in r["events"][:3])
            parts.append(f"{r['anomaly']['anomaly_id']} ({r['anomaly']['severity']}): {r['anomaly']['reason'][:140]}. Main event types: {ev}.")
        elif o["tool"] == "find_runbook":
            parts.append("No runbook fits well." if r.get("abstain") or not r.get("runbooks")
                         else f"Runbook {r['runbooks'][0]['runbook_id']}: " + "; ".join(r["runbooks"][0]["actions"][:2]))
        elif o["tool"] == "investigate_incident" and "chain" in r:
            parts.append(f"Incident team on {r['anomaly_id']}: {len(r['chain'])} accepted link(s); risk band {r['risk_band']}; "
                         + (f"proposed {'; '.join(r['proposed_actions'][:2])}, waiting for a human." if r["proposed_actions"]
                            else "no action proposed."))
        elif o["tool"] == "system_profile":
            parts.append(f"{r.get('system')}: {r.get('events')} events from {r.get('time_from')} to {r.get('time_to')}.")
    return " ".join(parts) or "I could not find facts for that question."


def ask(question: str, use_llm: bool = True) -> dict:
    """The Orchestrator in chat mode: routing depends on the question, so here it is an agent."""
    t0 = time.perf_counter()
    USE_LLM_FOR_TEAM["on"] = use_llm
    llm = get_llm("reasoning") if use_llm else None
    obs, plan_by, errs, rejected = [], "rules", [], []
    if llm is not None:
        menu = "\n".join(f"- {k}: {v[1]}" for k, v in TOOLS.items())
        for _ in range(MAX_CALLS):
            seen = json.dumps([{"tool": o["tool"], "dataset": o["dataset"], "result": o["result"]} for o in obs], default=str)[:3500]
            try:
                n = llm.with_structured_output(Next).invoke(mask_for_llm(
                    "You answer questions about six log systems using read-only tools. The systems:\n"
                    + "".join(f"- {k}: {v}\n" for k, v in SYSTEM_NOTES.items())
                    + "A question asking what to do needs find_runbook on the right system before you answer.\n"
                    f"Tools:\n{menu}\nQuestion: {question}\nResults so far: {seen}\n"
                    + (f"Critic refused: {rejected}\n" if rejected else "")
                    + "Reply with the next tool to call (tool = its name, plus dataset and arg), or tool = 'answer' if the results are enough."))
            except Exception as e:
                errs.append(str(e)[:120])
                break
            tool = n.tool.strip()
            if tool not in TOOLS:
                break
            ds = n.dataset.strip().lower()
            if tool != "risk_overview" and ds not in SYSTEMS:
                ds = _system_in(question) or "bgl"
            ds, why = _check_call(tool, ds, n.arg, question, obs)
            if why:                                     # the Critic refuses the call; the agent sees why next round
                rejected.append(why)
                if len(rejected) >= 2:
                    break
                continue
            if any(o["tool"] == tool and o["dataset"] == ds and o["arg"] == n.arg for o in obs):
                break                                   # repeating itself: stop
            obs.append({"tool": tool, "dataset": ds, "arg": n.arg, "result": _run(tool, ds, n.arg), "by": "llm"})
            plan_by = "llm"
    if not obs:                                         # no LLM, or it chose nothing: rules router
        for tool, ds, arg in _rule_plan(question):
            ds, why = _check_call(tool, ds, arg, question, obs)   # the same Critic checks the rules router's calls
            if why:
                rejected.append(why)
                continue
            obs.append({"tool": tool, "dataset": ds, "arg": arg, "result": _run(tool, ds, arg), "by": "rules"})
        plan_by = "rules"
    facts = [o["result"] for o in obs]
    known_ids = _ids([f for f in facts if "error" not in f])
    text, ids, by, gate = None, [], "rules", "rules answer"
    if llm is not None:
        try:
            a = llm.with_structured_output(Answer).invoke(mask_for_llm(
                f"Question: {question}\nTool results: {json.dumps(facts, default=str)[:5000]}\n"
                "Answer in at most 3 sentences: what is happening, which event types show it, and what to do next "
                "if the results include actions. Use only numbers and ids that appear in the tool results."))
            bad = check_numbers(a.text, facts)
            if bad:
                gate = f"blocked numbers {bad[:5]} -> rules answer"
            elif len(a.text.strip()) < 40:
                gate = "too thin -> rules answer"
            else:
                text, ids, by, gate = a.text.strip(), [i for i in a.evidence_ids if i in known_ids], "llm", "passed"
        except Exception as e:
            errs.append(str(e)[:120])
    if text is None:
        text = _rules_answer(obs)
    if not obs and rejected:                            # every call was refused: say why instead of "no facts"
        text = ("That anomaly id does not exist in any of the six systems, so there is nothing to explain. "
                "Ask which system is most at risk to see real alerts and their ids.")
        by, gate = "rules", "critic refused the call"
    if not ids:
        ids = sorted(known_ids)[:6]
    return {"question": question, "answer": text, "evidence_ids": ids, "answer_by": by, "tools_chosen_by": plan_by,
            "gate": gate, "critic_refused": rejected, "facts_summary": _rules_answer(obs), "calls": [{k: o[k] for k in ("tool", "dataset", "arg", "by")} for o in obs],
            "observations": obs, "errors": errs, "model": model_name("reasoning") if llm is not None else "rules",
            "tools_via": "mcp" if os.environ.get("LOGPULSE_TOOLS", "").lower() == "mcp" else "in-process",
            "seconds": round(time.perf_counter() - t0, 1)}
