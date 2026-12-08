"""Incident response (Milestone 3): three agents work one incident; each next step depends on what the last found.

  Timeline tool       code   event types in the hour before and during the anomaly; nothing after it (no peeking)
  Correlation agent   LLM    picks which event-type pairs to test  -> Lagged-link tool (code: Granger + follow-rate lift)
                             Critic (code) keeps a link only if both events are in this incident, the cause came first,
                             p < 0.01 and lift >= 1.5. If nothing survives, the agent gets the reasons and tries once more.
  Prediction agent    LLM    reads the validated risk tool + accepted links; names what to watch for next and whether to
                             escalate. Critic: watch items must come from accepted links or this incident; escalation
                             must agree with the risk band / severity.
  Route               code   Advisor only when escalated or the anomaly is High; otherwise "keep watching".
  Advisor agent       LLM    writes runbook searches -> BM25 (code, abstains when weak) -> picks actions.
                             Code adds confidence + evidence IDs and withholds actions an operator rejected before
                             on a similar incident (feedback memory).
  Human approval      LangGraph interrupt: nothing executes; decisions go to runs/decisions.jsonl.
Every LLM step has a rules fallback, so the graph also runs with no LLM. Links read "precedes and predicts", never "causes".
"""
from __future__ import annotations

import json
import operator
import os
import sqlite3
import time
import uuid
from pathlib import Path
from typing import Annotated, TypedDict

import pandas as pd
from langgraph.checkpoint.sqlite import SqliteSaver
from langgraph.graph import END, START, StateGraph
from langgraph.types import Command, interrupt
from pydantic import BaseModel, Field

from logpulse.agents.llm import get_llm, model_name
from logpulse.agents.runbooks import (MIN_SCORE, confidence, recall_feedback, record_decision, search_runbooks,
                                      signal_matches)
from logpulse.agents.tools import mask_for_llm
from logpulse.agents.validator import check_facts
from logpulse.common import config
from logpulse.detect.predict import risk_now
from logpulse.xai.causal import lagged_link
from logpulse.xai.timeline import incident_timeline, scope_of

MAX_TESTS_PER_ROUND = 4
MAX_WATCH = 3


# ---------- structured outputs the LLM must fill ----------
class Pair(BaseModel):
    cause: str = Field(description="event_id that appeared first, e.g. T12")
    effect: str = Field(description="event_id that appeared later")
    why: str = Field(description="one short sentence")


class Hypotheses(BaseModel):
    pairs: list[Pair] = Field(description="at most 4 pairs to test")


class Choice(BaseModel):
    pair_ids: list[str] = Field(description="at most 4 pair ids from the list, e.g. P2")
    why: str = Field(description="one short sentence")


class WatchItem(BaseModel):
    event_id: str
    within_min: int = Field(description="minutes after the incident, 5 to 60")
    why: str


class Forecast(BaseModel):
    watch: list[WatchItem] = Field(description="at most 3 events to watch for next")
    escalate: bool
    reason: str = Field(description="one sentence; only numbers that appear in the facts")


class Queries(BaseModel):
    queries: list[str] = Field(description="at most 3 short runbook search queries")


class Pick(BaseModel):
    action_id: str
    why: str


class Plan(BaseModel):
    actions: list[Pick] = Field(description="at most 3 action ids from the runbooks shown")
    summary: str = Field(description="two sentences for the operator; only numbers that appear in the facts")


class State(TypedDict, total=False):
    dataset: str
    anomaly_id: str
    use_llm: bool
    timeline: dict
    where: str
    chain: list
    rejected_links: list
    together: list
    risk: dict
    watch: list
    escalate: bool
    route: str
    proposals: list
    withheld: list
    summary: str
    decisions: list
    steps: Annotated[list, operator.add]


def _plain(x):
    return json.loads(json.dumps(x, default=str))


def _step(name, kind, by, summary, detail, t0):
    return {"name": name, "kind": kind, "by": by, "summary": summary, "detail": _plain(detail),
            "seconds": round(time.perf_counter() - t0, 2)}


def _ask(llm, schema, prompt):
    try:
        return llm.with_structured_output(schema).invoke(mask_for_llm(prompt)), None
    except Exception as e:                      # timeout, bad JSON, no server: caller uses the rules path
        return None, str(e)[:160]


def _llm(state):
    return get_llm("reasoning") if state.get("use_llm") else None


def _ts(x):
    return pd.Timestamp(x)


# ---------- nodes ----------
def n_timeline(s: State) -> dict:
    t0 = time.perf_counter()
    tl = _plain(incident_timeline(s["dataset"], s["anomaly_id"]))
    where, scope = scope_of(s["dataset"], tl["anomaly"]["unit_id"])
    return {"timeline": tl, "where": where, "steps": [_step(
        "Timeline tool", "tool", "code",
        f"{len(tl['events'])} event types in {scope} from {tl['window']['from']} to the end of the anomaly "
        f"(nothing after it); {len(tl['other_anomalies'])} other anomalies within 6 h",
        {"events": tl["events"], "other_anomalies": tl["other_anomalies"]}, t0)]}


def _rule_pairs(ev, tried):
    """Rules path: consecutive event types in time order, busiest first."""
    order = sorted(ev, key=lambda e: _ts(e["first_seen"]))
    pairs = []
    for gap in (1, 2):
        for a, b in zip(order, order[gap:]):
            if _ts(a["first_seen"]) < _ts(b["first_seen"]) and (a["event_id"], b["event_id"]) not in tried:
                pairs.append((a["event_id"], b["event_id"], "rules: consecutive in time", a["during"] + b["during"]))
    pairs.sort(key=lambda p: -p[3])
    return [p[:3] for p in pairs[:MAX_TESTS_PER_ROUND]]


def _candidate_pairs(ev, k=12):
    """Code lists the pairs that are valid at all (both in this incident, cause seen first); the agent chooses."""
    def unusual(e):
        return e["during"] / ((e["expected_during"] or 0) + 1)
    order = sorted(ev, key=lambda e: _ts(e["first_seen"]))
    out = []
    for i, a in enumerate(order):
        for b in order[i + 1:]:
            gap = (_ts(b["first_seen"]) - _ts(a["first_seen"])).total_seconds()
            if gap > 0:
                out.append({"cause": a["event_id"], "effect": b["event_id"], "cause_name": a["name"], "effect_name": b["name"],
                            "seconds_apart": round(gap, 1), "unusual": round(unusual(a) + unusual(b), 1)})
    out.sort(key=lambda x: -x["unusual"])
    return [{"pair_id": f"P{n}", **x} for n, x in enumerate(out[:k], 1)]


def n_correlation(s: State) -> dict:
    ds, tl = s["dataset"], s["timeline"]
    ev = tl["events"]
    ids = {e["event_id"]: e for e in ev}
    llm = _llm(s)
    t0 = time.perf_counter()
    tried, tests, accepted, rejected, rounds, feedback = set(), [], [], [], [], ""
    cands = _candidate_pairs(ev)
    by_id = {c["pair_id"]: c for c in cands}
    for rnd in (1, 2):
        pairs, by, err = None, "rules", None
        if llm is not None:
            open_c = [c for c in cands if (c["cause"], c["effect"]) not in tried]
            h, err = (None, "no untested pairs left") if not open_c else _ask(
                llm, Choice,
                "You are the Correlation agent for a log incident. Choose up to 4 pairs to test for 'cause appears "
                "first and predicts effect'. Pick pairs that would explain the incident: an unusual or error event "
                "leading to another (higher 'unusual' = further above its normal level).\n"
                f"Incident: {tl['anomaly']['reason'][:300]}\nPairs: {json.dumps(open_c)}{feedback}")
            if h is not None and h.pair_ids:
                pick = [by_id[x.strip().upper()] for x in h.pair_ids if x.strip().upper() in by_id]
                if pick:
                    pairs, by = [(c["cause"], c["effect"], h.why) for c in pick], "llm"
        if pairs is None:
            pairs = _rule_pairs(ev, tried)
        pairs = [p for p in pairs if (p[0], p[1]) not in tried][:MAX_TESTS_PER_ROUND]
        for c, e, why in pairs:
            tried.add((c, e))
            base = {"cause": c, "effect": e, "agent_why": why, "round": rnd, "proposed_by": by}
            if c not in ids or e not in ids:
                rejected.append({**base, "critic": "event id is not in this incident's timeline"})
                continue
            if _ts(ids[c]["first_seen"]) >= _ts(ids[e]["first_seen"]):
                rejected.append({**base, "critic": f"time order: {c} was not seen before {e} in this incident"})
                continue
            r = lagged_link(ds, c, e, until=tl["anomaly"]["end"], where=s["where"])
            tests.append(r)
            row = {**base, **r, "cause_name": ids[c]["name"], "effect_name": ids[e]["name"]}
            (accepted if r["significant"] else rejected).append({**row, "critic": r["why"]})
        rounds.append({"round": rnd, "by": by, "pairs": [list(p) for p in pairs], "llm_error": err})
        if accepted or llm is None:
            break
        feedback = ("\nCritic rejected every link: " + "; ".join(f"{x['cause']}->{x['effect']}: {x['critic']}"
                                                              for x in rejected[-4:]) + ". Choose different pairs.")
    chain = sorted(accepted, key=lambda x: _ts(ids[x["cause"]]["first_seen"]))
    groups = {}
    for e in ev:                                # event types that start in the same second: one burst
        groups.setdefault(str(e["first_seen"])[:19], []).append(e["event_id"])
    together = [g for g in groups.values() if len(g) > 1]
    by = rounds[-1]["by"] if rounds else "rules"
    steps = [
        _step("Correlation agent", "agent", by,
              f"Proposed {sum(len(r['pairs']) for r in rounds)} pair(s) in {len(rounds)} round(s)"
              + (" (second round after the Critic sent the reasons back)" if len(rounds) > 1 else ""),
              {"rounds": rounds, "model": model_name("reasoning") if llm is not None else "rules"}, t0),
        _step("Lagged-link tool", "tool", "code", f"Ran {len(tests)} test(s): Granger F-test + follow-rate lift",
              {"tests": tests}, t0),
        _step("Critic", "agent", "rules check",
              f"Kept {len(chain)} link(s), rejected {len(rejected)}"
              + ("" if chain else " -> no supported chain; the incident is reported without one"),
              {"accepted": chain, "rejected": rejected, "rule": "in this incident, cause first, p < 0.01, lift >= 1.5"}, t0)]
    return {"chain": chain, "rejected_links": rejected, "together": together, "steps": steps}


def _allowed_escalate(sev, band, chain):
    return band in ("High", "Incident now") or sev == "High" or (bool(chain) and sev != "Low")


def n_prediction(s: State) -> dict:
    ds, tl, chain = s["dataset"], s["timeline"], s.get("chain", [])
    sev = tl["anomaly"]["severity"]
    t0 = time.perf_counter()
    if ds == "hdfs":
        risk = {"available": False, "reason": "HDFS sessions are independent blocks: no time-to-failure risk (see predict.py)"}
    else:
        risk = risk_now(ds, at=tl["anomaly"]["end"])
    band = risk.get("band", "unknown")
    cands = {}
    for l in chain:                             # effect expected again within its lag (+10 min margin)
        cands.setdefault(l["effect"], {"event_id": l["effect"], "name": l["effect_name"], "max_within": min(60, int(l["lag_min"] or 1) + 10),
                                       "source": f"link {l['cause']} -> {l['effect']} (lag {l['lag_min']} min)"})
    for e in sorted(tl["events"], key=lambda e: -e["during"])[:4]:
        cands.setdefault(e["event_id"], {"event_id": e["event_id"], "name": e["name"], "max_within": 30,
                                         "source": f"seen {e['during']} times during the incident"})
    llm = _llm(s)
    watch, escalate, reason, by, err, notes = None, None, "", "rules", None, []
    if llm is not None:
        f, err = _ask(llm, Forecast,
                      "You are the Prediction agent. From the risk tool and the accepted links, say which events to "
                      "watch for next (event_id from the candidates only) and whether to escalate to the Advisor now.\n"
                      f"Severity: {sev}. Risk tool: {json.dumps(risk)}\nAccepted links: "
                      f"{json.dumps([{k: l[k] for k in ('cause', 'effect', 'lag_min', 'lift')} for l in chain])}\n"
                      f"Candidates: {json.dumps(list(cands.values()))}")
        if f is not None:
            by, escalate, reason = "llm", bool(f.escalate), f.reason.strip()
            watch = []
            for w in f.watch[:MAX_WATCH]:
                eid = w.event_id.strip().upper()
                if eid not in cands:
                    notes.append(f"dropped {eid}: not an accepted-link effect or an incident event")
                    continue
                watch.append({**cands[eid], "within_min": max(5, min(int(w.within_min), cands[eid]["max_within"])), "why": w.why})
    if watch is None or not watch:
        watch = [{**c, "within_min": c["max_within"], "why": "rules: " + c["source"]} for c in list(cands.values())[:MAX_WATCH]]
    if ds == "hdfs":                            # a finished block session has no "next" events to watch
        watch = []
    ok = _allowed_escalate(sev, band, chain)
    if escalate is None:
        escalate, reason = ok, f"rules: severity {sev}, risk band {band}, {len(chain)} accepted link(s)"
    elif escalate and not ok:
        notes.append(f"escalation rejected: severity {sev}, risk band {band} and no accepted link do not support it")
        escalate = False
    elif not escalate and band in ("High", "Incident now") and sev == "High":
        notes.append("stand-down rejected: High severity with a High risk band must go to the Advisor")
        escalate = True
    low = reason.lower()
    wrong_band = ("high risk" in low and band != "High") or ("low risk" in low and band in ("High", "Incident now"))
    if check_facts(reason, {"risk": risk, "chain": chain, "timeline": tl}) or wrong_band:
        notes.append("reason rewritten: " + ("it named a risk level the risk tool did not give" if wrong_band
                                             else "it had a number that is not in the facts"))
        reason = f"severity {sev}, risk band {band}, {len(chain)} accepted link(s)"
    route = "advise" if escalate or sev == "High" else "watch"
    return {"risk": risk, "watch": watch, "escalate": escalate, "route": route, "steps": [
        _step("Risk tool", "tool", "code",
              (f"Risk band {band} ({risk.get('kind')})" if risk.get("available") else risk.get("reason", "no risk")),
              risk, t0),
        _step("Prediction agent", "agent", by,
              (f"Watch for {', '.join(w['event_id'] for w in watch)}" if watch else "Nothing to watch (finished block session)")
              + f"; escalate = {escalate}. {reason}",
              {"watch": watch, "escalate": escalate, "reason": reason, "llm_error": err}, t0),
        _step("Critic", "agent", "rules check", "; ".join(notes) if notes else "Watch list and escalation are supported",
              {"notes": notes}, t0),
        _step("Route", "gate", "code", "Advisor" if route == "advise" else "Keep watching (no Advisor: not escalated, not High)",
              {"route": route}, t0)]}


def n_advisor(s: State) -> dict:
    ds, tl, chain = s["dataset"], s["timeline"], s.get("chain", [])
    t0 = time.perf_counter()
    ev = tl["events"]
    event_ids = [e["event_id"] for e in ev]
    texts = [f"{e['name']} {e['text']}" for e in ev]
    memory = recall_feedback(ds, event_ids)
    llm = _llm(s)
    queries, by, err = None, "rules", None
    if llm is not None:
        q, err = _ask(llm, Queries, "You are the Advisor agent. Write up to 3 short search queries to find runbooks "
                                    f"for this incident.\nEvents: {json.dumps([e['name'] for e in ev])}\n"
                                    f"Links: {json.dumps([[l['cause_name'], l['effect_name']] for l in chain])}")
        if q is not None and q.queries:
            queries, by = [x for x in q.queries if x.strip()][:3], "llm"
    if not queries:
        queries = [" ".join(e["name"] for e in sorted(ev, key=lambda e: -e["during"])[:4])]
    found = {}
    for qq in queries:
        for r in search_runbooks(qq, ds)["results"]:
            if r["score"] > found.get(r["runbook_id"], {}).get("score", -1):
                found[r["runbook_id"]] = {**r, "query": qq}
    usable = {k: v for k, v in found.items() if v["score"] >= MIN_SCORE}
    steps = [_step("Runbook search tool", "tool", "code",
                   f"{len(queries)} quer(ies) -> {len(usable)} runbook(s) above score {MIN_SCORE}"
                   + ("" if usable else ": abstain"),
                   {"queries": queries, "results": [{k: v[k] for k in ("runbook_id", "title", "score", "query")}
                                                    for v in found.values()], "query_by": by, "llm_error": err}, t0)]
    if not usable:
        summary = "No runbook matches this incident well enough; hand the evidence to an engineer."
        steps.append(_step("Advisor agent", "agent", by, "Abstained: " + summary, {"memory": memory}, t0))
        return {"proposals": [], "withheld": [], "summary": summary, "steps": steps}
    actions = {a["action_id"]: {**a, "runbook_id": rb["runbook_id"], "runbook": rb["title"], "score": rb["score"],
                                "signals": rb["signals"]} for rb in usable.values() for a in rb["actions"]}
    picks, summary, by2, err2 = None, "", "rules", None
    if llm is not None:
        p, err2 = _ask(llm, Plan, "You are the Advisor agent. Pick up to 3 actions (action_id exactly as shown) that fit "
                                  "this incident. Read-only checks first. Then a two-sentence summary for the operator.\n"
                                  f"Incident: severity {tl['anomaly']['severity']}; events: {json.dumps([e['name'] for e in ev][:8])}\n"
                                  f"Risk: {json.dumps(s.get('risk', {}))}\nActions: "
                                  + json.dumps([{k: a[k] for k in ('action_id', 'action', 'impact', 'risk', 'runbook')}
                                                for a in actions.values()]))
        if p is not None and p.actions:
            picks, summary, by2 = [(x.action_id.strip().upper(), x.why) for x in p.actions][:3], p.summary.strip(), "llm"
    notes = []
    if picks:
        bad = [a for a, _ in picks if a not in actions]
        if bad:
            notes.append(f"dropped {bad}: not in the retrieved runbooks")
        picks = [(a, w) for a, w in picks if a in actions]
    if not picks:
        best = max(usable.values(), key=lambda r: r["score"])
        picks = [(a["action_id"], "rules: top runbook") for a in best["actions"][:2]]
        by2 = "rules"
    rejected_before = {m["action_id"]: m for m in memory if m.get("decision") == "reject"}
    proposals, withheld = [], []
    for aid, why in picks:
        a = actions[aid]
        if aid in rejected_before:
            m = rejected_before[aid]
            withheld.append({**a, "why_withheld": f"operator rejected this on {m['at']} for a similar incident "
                                                  f"(similarity {m['similarity']}): {m.get('note') or 'no note'}"})
            continue
        hits = signal_matches(a, texts)
        proposals.append({**a, "why": why, "matched_signals": hits, "confidence": confidence(a["score"], len(hits)),
                          "evidence_ids": tl["anomaly"]["evidence_ids"][:3]
                          + [f"{l['cause']}->{l['effect']}" for l in chain][:2],
                          "status": "waiting for approval"})
    facts = {"timeline": tl, "chain": chain, "risk": s.get("risk", {}), "proposals": proposals}
    if not summary or check_facts(summary, facts):
        summary = (f"{tl['anomaly']['severity']} incident in {tl['scope']}: "
                   + ", ".join(e["name"] for e in sorted(ev, key=lambda e: -e["during"])[:3])
                   + f". Suggested first step: {proposals[0]['action'] if proposals else 'see withheld actions'}.")
        if by2 == "llm":
            notes.append("summary rewritten by rules: it had a number that is not in the facts")
    if withheld:
        notes.append(f"withheld {len(withheld)} action(s) an operator rejected before")
    steps += [_step("Advisor agent", "agent", by2, f"Proposed {len(proposals)} action(s). {summary}",
                    {"picks": picks, "memory_recalled": memory, "llm_error": err2}, t0),
              _step("Critic", "agent", "rules check", "; ".join(notes) if notes else "Actions come from retrieved runbooks; summary grounded",
                    {"notes": notes, "withheld": withheld}, t0)]
    return {"proposals": proposals, "withheld": withheld, "summary": summary, "steps": steps}


def n_approval(s: State) -> dict:
    t0 = time.perf_counter()
    props = s.get("proposals", [])
    if not props:
        return {"decisions": [], "steps": [_step("Human approval", "human", "operator", "Nothing to approve", {}, t0)]}
    answer = interrupt({"proposals": props, "summary": s.get("summary", "")})   # the graph pauses here
    rows = []
    ev_ids = [e["event_id"] for e in s["timeline"]["events"]]
    for p in props:
        d = (answer or {}).get(p["action_id"], {})
        if d.get("decision") in ("approve", "reject"):
            rows.append(record_decision(s["dataset"], s["anomaly_id"], ev_ids, p, d["decision"], d.get("note", "")))
    return {"decisions": rows, "steps": [_step(
        "Human approval", "human", "operator",
        f"{sum(r['decision'] == 'approve' for r in rows)} approved, {sum(r['decision'] == 'reject' for r in rows)} rejected. "
        "Nothing executes: approved actions are handed to the on-call engineer; every decision is logged.",
        {"decisions": rows}, t0)]}


def build_incident_graph(checkpointer=None):
    g = StateGraph(State)
    for name, fn in (("timeline", n_timeline), ("correlation", n_correlation), ("prediction", n_prediction),
                     ("advisor", n_advisor), ("approval", n_approval)):
        g.add_node(name, fn)
    g.add_edge(START, "timeline")
    g.add_edge("timeline", "correlation")
    g.add_edge("correlation", "prediction")
    g.add_conditional_edges("prediction", lambda s: s["route"], {"advise": "advisor", "watch": END})
    g.add_edge("advisor", "approval")
    g.add_edge("approval", END)
    return g.compile(checkpointer=checkpointer)


_GRAPH = None


def graph():
    global _GRAPH
    if _GRAPH is None:
        config.RUNS_DIR.mkdir(parents=True, exist_ok=True)
        conn = sqlite3.connect(config.RUNS_DIR / "incidents.sqlite", check_same_thread=False)
        _GRAPH = build_incident_graph(SqliteSaver(conn))
    return _GRAPH


def start_incident(dataset: str, anomaly_id: str, use_llm: bool = True) -> tuple[str, dict, bool]:
    """Run until done or until the human-approval pause. Returns (thread_id, state, waiting_for_human)."""
    tid = f"{dataset}:{anomaly_id}:{uuid.uuid4().hex[:6]}"
    cfg = {"configurable": {"thread_id": tid}}
    graph().invoke({"dataset": dataset, "anomaly_id": anomaly_id, "use_llm": use_llm, "steps": []}, cfg)
    st = graph().get_state(cfg)
    _remember(tid, dataset, anomaly_id, use_llm, bool(st.next))
    return tid, st.values, bool(st.next)


def resume_incident(thread_id: str, decisions: dict) -> dict:
    """decisions = {action_id: {"decision": "approve"|"reject", "note": str}}"""
    cfg = {"configurable": {"thread_id": thread_id}}
    graph().invoke(Command(resume=decisions), cfg)
    st = graph().get_state(cfg).values
    with open(config.RUNS_DIR / "incidents.jsonl", "a", encoding="utf-8") as fh:
        fh.write(json.dumps(_plain({"thread_id": thread_id, "dataset": st["dataset"], "anomaly_id": st["anomaly_id"],
                                    "steps": [{k: x[k] for k in ("name", "by", "summary")} for x in st["steps"]]})) + "\n")
    return st


def stream_incident(dataset: str, anomaly_id: str, use_llm: bool = True):
    """Same as start_incident, but yields ("step", step) as each agent finishes, then ("done", (tid, state, waiting))."""
    tid = f"{dataset}:{anomaly_id}:{uuid.uuid4().hex[:6]}"
    cfg = {"configurable": {"thread_id": tid}}
    for upd in graph().stream({"dataset": dataset, "anomaly_id": anomaly_id, "use_llm": use_llm, "steps": []}, cfg,
                              stream_mode="updates"):
        for node, val in upd.items():
            if isinstance(val, dict):
                for stp in val.get("steps", []):
                    yield "step", stp
    st = graph().get_state(cfg)
    _remember(tid, dataset, anomaly_id, use_llm, bool(st.next))
    yield "done", (tid, st.values, bool(st.next))


RUN_INDEX = (Path(os.environ["LOGPULSE_RUN_INDEX"]) if os.environ.get("LOGPULSE_RUN_INDEX")    # tests / evals keep
             else config.RUNS_DIR / "incident_threads.jsonl")                              # the demo list clean


def _remember(tid: str, dataset: str, anomaly_id: str, use_llm: bool, waiting: bool):
    from datetime import datetime
    row = {"thread_id": tid, "dataset": dataset, "anomaly_id": anomaly_id, "at": datetime.now().isoformat(timespec="seconds"),
           "model": model_name("reasoning") if use_llm and get_llm("reasoning") is not None else "rules", "waiting": waiting}
    with open(RUN_INDEX, "a", encoding="utf-8") as fh:
        fh.write(json.dumps(row) + "\n")


def previous_runs(dataset: str, anomaly_id: str) -> list[dict]:
    """Earlier runs of this incident, newest first. Each can be re-opened from its SQLite checkpoint."""
    if not RUN_INDEX.exists():
        return []
    rows = [json.loads(x) for x in RUN_INDEX.read_text(encoding="utf-8").splitlines() if x.strip()]
    return [r for r in reversed(rows) if r["dataset"] == dataset and r["anomaly_id"] == anomaly_id]


def load_run(thread_id: str) -> tuple[dict, bool]:
    st = graph().get_state({"configurable": {"thread_id": thread_id}})
    return st.values, bool(st.next)
