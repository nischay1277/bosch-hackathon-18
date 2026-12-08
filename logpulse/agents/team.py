"""Team chat (v4): a supervisor hands each question or alert to up to four specialists, on any of the 6 systems.

    question / alert -> supervisor ---- LLM picks the specialists (keywords if no LLM); code tracks what the chat is about
                     -> specialists --- run in parallel; code tools, so every number and sentence they report is computed
                                        log_analysis "what happened" · correlation "what is connected"
                                        prediction "what is next" · recommendation "what should we do"
                     -> review -------- code: a part of the question nobody covered gets one more specialist (once)
                     -> writer -------- LLM, at most 3 sentences from the findings only
                     -> gate ---------- numbers must be in the findings and keep their label; no "caused"; else code text
Memory: each chat is a LangGraph thread in runs/chats.sqlite (messages + which system / alert it is about), so a
follow-up like "and what should we do about it?" works. Nothing executes: actions wait for Approve / Reject.
Design from the second team build (supervisor + 4 specialists), rebuilt on our 6 system bundles and local Ollama.
"""
from __future__ import annotations

import json
import operator
import re
import sqlite3
import threading
import time
import uuid
from typing import Annotated, TypedDict

import duckdb
import pandas as pd
from langgraph.checkpoint.sqlite import SqliteSaver
from langgraph.graph import END, START, StateGraph
from langgraph.types import Send
from pydantic import BaseModel, Field

from logpulse.agents import chat, runbooks
from logpulse.agents.llm import get_llm, model_name
from logpulse.agents.tools import mask_for_llm
from logpulse.agents.validator import check_facts
from logpulse.common import config
from logpulse.detect.predict import risk_now
from logpulse.xai.timeline import _events, incident_timeline, scope_of

NAME = {"bgl": "BGL supercomputer", "hdfs": "HDFS storage cluster", "openssh": "OpenSSH login server",
        "proxifier": "Proxifier network proxy", "healthapp": "HealthApp backend", "windows": "Windows servers"}
TITLE = {"log_lookup": "Log lookup", "log_analysis": "Log analysis", "correlation": "Correlation", "prediction": "Prediction",
         "recommendation": "Recommendation"}
ASKS = {"log_analysis": "what happened: alerts, counts, which components, is it normal",
        "correlation": "what is connected: which events precede and predict others, order of events, similar past alerts",
        "prediction": "what is next: risk band now, what to watch for, whether it gets worse",
        "recommendation": "what to do: runbook actions with confidence, impact and risk, or 'no action'"}
KEYWORDS = {  # the rules router, and the review's check that each part of the question was covered
    "recommendation": r"\b(should|to do|fix|action\w*|recommend\w*|stop|solve|prevent|urgent|serious|how bad|impact|safe)\b",
    "correlation": r"\b(why|connect\w*|relat\w*|link\w*|caus\w*|correlat\w*|which anomal\w*|share|common|before|first|timeline|order|together|similar|start\w*)\b",
    "prediction": r"\b(next|predict\w*|future|will|worse|risk\w*|likely|forecast|soon|expect\w*)\b",
    "log_analysis": r"\b(what|wrong|happen\w*|error\w*|logs?|show|incident\w*|anomal\w*|alerts?|normal|problem\w*|status|how many|healthy|shape)\b",
}
SMALL_TALK = re.compile(r"^\s*(hi|hello|hey|thanks?|thank you|ok(ay)?|cool|great|bye|who are you\??|what can you do\??)[\s!.]*$", re.I)
OVERVIEW = re.compile(r"\b(all|every|which system|most at risk|overall|systems)\b", re.I)
CAUSE = re.compile(r"\b(caused by|was caused|is caused|causes|causing|root cause is|because of)\b", re.I)
RULE = {"p_max": 0.01, "lift_min": 1.5}
ROUTER_ROLE = "reasoning"   # same model as the writer: on a 4-6 GB laptop GPU, swapping two models costs ~10 s a turn


# ------------------------------------------------------------------ shared, cached tool results
_CACHE, _LOCK = {}, threading.RLock()       # re-entrant: _links reads _timeline inside the lock


def _cached(key, fn):
    with _LOCK:                                 # parallel specialists share one result per (tool, system, alert)
        if key not in _CACHE:
            _CACHE[key] = fn()
        return _CACHE[key]


def _timeline(ds, aid):
    return _cached(("timeline", ds, aid), lambda: incident_timeline(ds, aid))


def _links(ds, aid):
    from logpulse.agents.incident import n_correlation   # Granger + follow-rate lift, Critic keeps or rejects each pair
    def run():
        tl = _timeline(ds, aid)
        where, _ = scope_of(ds, tl["anomaly"]["unit_id"])
        return n_correlation({"dataset": ds, "timeline": tl, "where": where, "use_llm": False})
    return _cached(("links", ds, aid), run)


def _latest_high(ds):
    an = pd.read_parquet(config.processed_dir(ds) / "anomalies.parquet", columns=["anomaly_id", "severity", "start"])
    hi = an[an["severity"] == "High"].sort_values("start")
    return hi.iloc[-1]["anomaly_id"] if len(hi) else ""


def _hhmm(ts):
    return str(ts)[11:16]


def _finding(name, lines, facts, evidence=(), tools=(), actions=()):
    return {"agent": name, "title": TITLE[name], "lines": [l for l in lines if l], "facts": facts,
            "evidence_ids": list(evidence), "tools": list(tools), "actions": list(actions)}


# ------------------------------------------------------------------ the four specialists (code tools only)
def log_analysis(ds, aid, question=""):
    if not ds:                                  # no system named: the whole estate
        ov = chat.risk_overview()
        lines = [f"{NAME[r['system']]}: risk {r['risk_band_now']}; {r['high_anomalies_last_day_of_log']} serious alerts "
                 f"in the last day of its log, usually {r['high_per_day_usual']} a day." for r in ov["systems"][:3]]
        return _finding("log_analysis", lines, ov, tools=["risk_overview"])
    tl = _timeline(ds, aid)
    an = tl["anomaly"]
    hdfs = ds == "hdfs"
    lines = [f"Alert {aid} on the {NAME[ds]}, {an['start'][:16]} to {_hhmm(an['end']) if not hdfs else 'end of block'}, "
             f"severity {an['severity']}; the detectors saw {re.sub(r'(D\d|LGBM): ', '', an['reason'])}."]
    for e in sorted(tl["events"], key=lambda e: -e["during"])[:3]:
        exp = "" if e["expected_during"] is None else f" vs {e['expected_during']} expected"
        lines.append(f"{e['during']} {e['name']} lines in the alert{exp}.")
    new = [e for e in tl["events"] if e["new_type"]]
    if new:
        lines.append(f"{len(new)} new event types never seen in training.")
    where, label = scope_of(ds, an["unit_id"])
    span = "TRUE" if hdfs else f"ts >= TIMESTAMP '{an['start']}' AND ts < TIMESTAMP '{an['end']}'"
    comp = duckdb.connect().execute(f"""SELECT component, count(*) AS n FROM read_parquet('{_events(ds)}')
                                        WHERE {span} AND {where} GROUP BY 1 ORDER BY 2 DESC, 1""").df()
    if len(comp):
        lines.append(f"{len(comp)} components involved ({label}); most lines from {comp.iloc[0]['component']} "
                     f"({int(comp.iloc[0]['n'])} lines).")
    facts = {"anomaly": an, "events": tl["events"][:6], "components": comp.head(5).to_dict("records"),
             "profile": chat.system_profile(ds)}
    return _finding("log_analysis", lines, facts, an["evidence_ids"], ["incident_timeline", "components (DuckDB)", "system_profile"])


def correlation(ds, aid, question=""):
    tl, out = _timeline(ds, aid), _links(ds, aid)
    chain, rejected = out["chain"], out["rejected_links"]
    lines = [f"{l['cause_name']} precedes and predicts {l['effect_name']}: {l['lag_min']} min later, "
             f"{l['lift']}× more often than chance." for l in chain[:3]]
    if chain:
        lines.append(f"{len(chain)} links kept and {len(rejected)} rejected by the Critic (cause first, p < 0.01, lift ≥ 1.5).")
    else:
        lines.append(f"No link passed the Critic (cause first, p < 0.01, lift ≥ 1.5); {len(rejected)} tested.")
    order = sorted(tl["events"], key=lambda e: e["first_seen"])[:4]
    if ds != "hdfs" and order:
        lines.append("Order of events: " + " → ".join(f"{e['name']} ({_hhmm(e['first_seen'])})" for e in order) + ".")
    near = tl["other_anomalies"]
    if near:
        lines.append(f"{len(near)} other alerts within 6 h, {sum(o['same_location'] for o in near)} at the same place.")
        prev = [o for o in near if o["start"] < tl["anomaly"]["start"]]
        if prev:
            o = min(prev, key=lambda o: pd.Timestamp(tl["anomaly"]["start"]) - pd.Timestamp(o["start"]))
            lines.append(f"Closest earlier alert: {o['anomaly_id']} at {o['start'][:16]} (severity {o['severity']}); "
                         "it came first, which is not proof that it led to this one.")
    an = pd.read_parquet(config.processed_dir(ds) / "anomalies.parquet", columns=["severity", "start"])
    before = an[(an["severity"] == "High") & (an["start"] < pd.Timestamp(tl["anomaly"]["start"]))]
    lines.append(f"{len(before)} earlier serious alerts on this system." if len(before) else "No earlier serious alert on this system.")
    past = runbooks.recall_feedback(ds, [e["event_id"] for e in tl["events"]])
    for p in past[:2]:
        lines.append(f"On a similar past incident a person chose to {p['decision']} {p['action_id']}.")
    facts = {"links": chain, "rejected": len(rejected), "rule": RULE, "order": order, "nearby": near,
             "earlier_high": len(before), "past_decisions": past[:2]}
    return _finding("correlation", lines, facts, tl["anomaly"]["evidence_ids"], ["incident_timeline", "lagged_link (Granger + lift)", "decisions"])


def prediction(ds, aid, question=""):
    if not ds:
        ov = chat.risk_overview()
        lines = [f"Most at risk now: {NAME[ov['most_at_risk']]}."] + \
                [f"{NAME[r['system']]}: {r['risk_band_now']} ({r['risk_kind']})." for r in ov["systems"][:4]]
        return _finding("prediction", lines, ov, tools=["risk_overview"])
    if ds == "hdfs":
        p = chat.system_profile(ds)
        lines = [f"HDFS is checked block by block (test F1 {p.get('test_f1_real_labels')} on real labels); "
                 "there is no time-based forecast for HDFS yet."]
        facts = {"profile": p}
    else:
        r = risk_now(ds)
        lines = [f"Risk of more trouble now: {r.get('band', 'n/a')} ({r.get('kind', '')})."]
        if r.get("test_recall_high") is not None:
            lines.append(f"Tested on real past incidents: at High it caught {r['test_recall_high']} of alerts with precision "
                         f"{r['test_precision_high']} (base rate {r['test_base_rate']}), looking {r['horizon_min']} min ahead.")
        facts = {"risk": r}
    if not aid:
        return _finding("prediction", lines, facts, tools=["risk_now"])
    names = {e["event_id"] for e in _timeline(ds, aid)["events"]}
    watch = [l for l in _links(ds, aid)["chain"] if l["cause"] in names][:3]
    for l in watch:
        lines.append(f"Watch for {l['effect_name']} about {l['lag_min']} min after {l['cause_name']}.")
    if not watch:
        lines.append("No tested link to watch for next.")
    facts["watch"] = watch
    return _finding("prediction", lines, facts, _timeline(ds, aid)["anomaly"]["evidence_ids"], ["risk_now", "lagged_link"])


def recommendation(ds, aid, question=""):
    tl = _timeline(ds, aid)
    texts = [e["name"] for e in tl["events"][:6]] + [e.get("text", "") for e in tl["events"][:6]]
    res = runbooks.search_runbooks(question + " " + " ".join(texts), ds)
    if res["abstain"]:
        return _finding("recommendation", [f"No runbook fits this alert well enough ({res['why']}): no action suggested, keep watching."],
                        {"search": {"why": res["why"]}}, tl["anomaly"]["evidence_ids"], ["search_runbooks"])
    best = res["results"][0]
    hits = runbooks.signal_matches(best, texts)
    conf = runbooks.confidence(best["score"], len(hits))
    rejected = set()
    if runbooks.DECISIONS.exists():
        for line in runbooks.DECISIONS.read_text(encoding="utf-8").splitlines():
            r = json.loads(line) if line.strip() else {}
            if r.get("dataset") == ds and r.get("decision") == "reject":
                rejected.add(r.get("action_id"))
    keep = [a for a in best["actions"] if a["action_id"] not in rejected][:3]
    held = [a["action_id"] for a in best["actions"] if a["action_id"] in rejected]
    lines = [f"How bad: severity {tl['anomaly']['severity']}. Runbook \"{best['title']}\" fits (score {best['score']}, "
             f"confidence {conf})."]
    lines += [f"{a['action_id']}: {a['action']}. Impact: {a['impact']}. Risk: {a['risk']}." for a in keep]
    if held:
        lines.append(f"Held back {', '.join(held)}: rejected by a person before.")
    actions = [{**a, "runbook_id": best["runbook_id"], "confidence": conf} for a in keep]
    facts = {"runbook": {k: best[k] for k in ("runbook_id", "title", "score")}, "matched": hits, "actions": actions}
    return _finding("recommendation", lines, facts, tl["anomaly"]["evidence_ids"], ["search_runbooks", "decisions"], actions)


# ------------------------------------------------------------------ pasted log lines: the "log lookup" specialist
def _split_line(line: str):
    """(system, log part, other text) when a system's header layout fits the line, or the line from a later word on."""
    from logpulse.agents import run10
    starts = [0] + [m.end() for m in re.finditer(r"\s+", line[:200])]
    for i in starts:
        part = line[i:].strip()
        for ds in run10.SYSTEMS:
            if part and run10.get_adapter(ds).split(part) is not None:
                return ds, part, line[:i]
    return None, None, line


def _pasted(q: str):
    """Split a message into pasted log lines (they fit one system's layout) and the rest of the text."""
    found, rest = [], []
    for line in (l for l in q.splitlines() if l.strip()):
        ds, part, other = _split_line(line)
        if ds:
            found.append((ds, part))
        if other.strip():
            rest.append(other.strip())
    if not found:
        return [], q, None
    ds = max({d for d, _ in found}, key=lambda d: sum(x == d for x, _ in found))      # the system most lines fit
    return [l for d, l in found if d == ds][:20], " ".join(rest), ds


def _lookup(logs, ds):
    from logpulse.agents import run10
    return _cached(("lookup", tuple(logs), ds), lambda: run10.run(list(logs), ds, upto="log_analysis"))


def log_lookup(ds, aid, question=""):
    logs, _, lds = _pasted(question)
    if not logs:
        return _finding("log_lookup", ["No log line in the message fits any of the 6 systems' layouts."], {})
    r = _lookup(logs, lds)
    la, rows = r["steps"]["log_analysis"], [x for x in r["lines"] if x["fits"]]
    ins, lines = la["inside_alert"], []
    for x in rows[:3]:
        k = next((k for k in la["kinds"] if k["tid"] == x["tid"]), None)
        how = ("a NEW event type, never seen in training" if (k is None or k["new"])
               else f"{k['share_pct']}% of all {r['system']} lines" + (", rare" if k["rare"] else ""))
        lines.append(f"Line {x['n']} is from the {NAME[r['system']]}: event type \"{x['event']}\" ({how}); time {x['ts'] or 'unknown'}, "
                     f"component {x['component'] or '-'}, level {x['level'] or '-'}.")
    lines.insert(min(1, len(lines)), f"Verdict: {la['verdict']}. " + (f"It falls inside {ins['severity']} alert {ins['anomaly_id']}, flagged by "
                 f"{', '.join(ins['detectors'])} ({ins['reason']})." if ins else "No alert was raised at this time."))
    lines.append(f"{len(rows)} of {len(logs)} pasted line(s) fit the {NAME[r['system']]} log layout.")
    facts = {"system": r["system"], "raw": list(logs), "lines": [{k: x.get(k) for k in ("n", "ts", "component", "level", "event", "template")}
             for x in rows], "kinds": la["kinds"], "verdict": la["verdict"], "inside_alert": ins}
    return _finding("log_lookup", lines, facts, [ins["anomaly_id"]] if ins else [], ["parser (Drain3)", "log_analysis", "alerts"])


SPECIALISTS = {"log_lookup": log_lookup, "log_analysis": log_analysis, "correlation": correlation, "prediction": prediction,
               "recommendation": recommendation}


# ------------------------------------------------------------------ the graph
def _add(old, new):
    return [] if new is None else (old or []) + new        # None = start a new turn


class TeamState(TypedDict, total=False):
    messages: Annotated[list, operator.add]     # the chat, kept by the checkpointer
    question: str
    trigger: str                                # user | alert
    focus_in: dict                              # set by the caller for an alert
    use_llm: bool
    focus: dict                                 # {"dataset", "anomaly_id"}: what this chat is about
    plan: list
    route: str                                  # how the specialists were chosen: llm | rules | alert
    findings: Annotated[list, _add]
    extra: list
    rounds: int
    t0: float
    note: str                                   # code-written first sentence (an alert id that does not exist)


class Route(BaseModel):
    specialists: list[str] = Field(default_factory=list,
                                   description="every specialist the question needs: log_analysis, correlation, prediction, recommendation")
    reply: str = Field(default="", description="only for greetings or topics outside these logs: one short sentence")


class Written(BaseModel):
    text: str = Field(description="the answer, at most 3 short sentences")


def _keywords(q):
    return [n for n, rx in KEYWORDS.items() if re.search(rx, q, re.I)]


def _focus(q, old, given):
    if given:
        return given
    m = re.search(r"A-[0-9a-f]{16}", q)
    if m and chat._system_of(m.group(0)):
        return {"dataset": chat._system_of(m.group(0)), "anomaly_id": m.group(0)}
    ds = chat._system_in(q)
    if ds and ds != (old or {}).get("dataset"):
        return {"dataset": ds, "anomaly_id": _latest_high(ds)}
    if not ds and OVERVIEW.search(q):
        return {"dataset": "", "anomaly_id": ""}
    return old or {"dataset": "", "anomaly_id": ""}


def supervisor(s: TeamState) -> dict:
    q, t0 = s["question"], time.perf_counter()
    logs, rest, lds = _pasted(q) if s.get("trigger") != "alert" else ([], q, None)
    if logs:                                     # pasted log lines: the chat is now about that system and alert
        ins = _lookup(logs, lds)["steps"]["log_analysis"]["inside_alert"]
        focus = {"dataset": lds, "anomaly_id": ins["anomaly_id"] if ins else ""}
    else:
        focus = _focus(q, s.get("focus"), s.get("focus_in"))
    unknown = [i for i in dict.fromkeys(re.findall(r"A-[0-9a-f]{16}", q)) if not chat._system_of(i)]
    base = {"focus": focus, "findings": None, "extra": [], "rounds": 0, "t0": t0,
            "note": f"There is no alert {', '.join(unknown)} in any of the 6 systems." if unknown else "",
            "messages": [{"role": "user", "text": q, "at": time.strftime("%H:%M:%S")}]}
    if s.get("trigger") == "alert":             # an alert: code sends every specialist, nothing gets skipped
        return {**base, "plan": [n for n in SPECIALISTS if n != "log_lookup"], "route": "alert"}
    if logs:                                     # code sends the log lookup, plus whatever the rest of the text asks
        more = [n for n in _keywords(rest) if n != "log_analysis"] if focus["anomaly_id"] else []
        return {**base, "plan": ["log_lookup"] + more, "route": "log lines"}
    if SMALL_TALK.match(q):
        return {**base, "plan": [], "route": "rules"}
    llm = get_llm(ROUTER_ROLE) if s.get("use_llm", True) else None
    plan, route = [], "rules"
    if llm is not None:
        past = "\n".join(f"{m['role']}: {m['text'][:200]}" for m in (s.get("messages") or [])[-4:])
        prompt = ("You are the supervisor of four specialists who read the logs of 6 systems: "
                  + "; ".join(f"{d} = {n}" for d, n in NAME.items()) + ".\nSpecialists:\n"
                  + "\n".join(f"- {n}: {a}" for n, a in ASKS.items())
                  + f"\nThe chat is about: {NAME.get(focus['dataset'], 'all systems')}"
                  + (f", alert {focus['anomaly_id']}" if focus.get("anomaly_id") else "")
                  + f".\nRecent chat:\n{past or '(none)'}\nQuestion: {q}\n"
                  "List one specialist for each thing the person asks; a question with two parts needs two. "
                  "Use as few as the question needs: 'why' or 'how did it start' = correlation; 'what should we do' = "
                  "recommendation; 'will it get worse' = prediction; 'what happened' = log_analysis. "
                  "Any question about the systems, a worry or a decision needs at least one specialist.")
        try:
            r = llm.with_structured_output(Route).invoke(mask_for_llm(prompt))
            plan, route = [p for p in r.specialists if p in SPECIALISTS and p != "log_lookup"], "llm"
        except Exception:                        # timeout or bad JSON: the keyword router
            plan = []
    if not plan:
        plan, route = (_keywords(q) or ["log_analysis"]), "rules"
    if not focus["dataset"]:                     # questions about all systems: only these two need no system
        plan = [p for p in plan if p in ("log_analysis", "prediction")] or ["log_analysis"]
    return {**base, "plan": list(dict.fromkeys(plan)), "route": route}


def _send(s, names):
    return [Send("specialist", {"name": n, "focus": s["focus"], "question": s["question"]}) for n in names]


def after_supervisor(s: TeamState):
    return _send(s, s["plan"]) if s["plan"] else "writer"


def specialist(p: dict) -> dict:
    t0 = time.perf_counter()
    f = p["focus"]
    if f["dataset"] and not f["anomaly_id"] and p["name"] not in ("prediction", "log_lookup"):
        return {"findings": [_finding(p["name"], [f"No serious alert on the {NAME[f['dataset']]} to look at."], {})]}
    try:
        out = SPECIALISTS[p["name"]](f["dataset"], f["anomaly_id"], p["question"])
    except Exception as e:                       # one specialist failing must not take the team down
        out = _finding(p["name"], [f"{TITLE[p['name']]} could not check this ({type(e).__name__})."], {})
    out["seconds"] = round(time.perf_counter() - t0, 1)
    return {"findings": [out]}


def review(s: TeamState) -> dict:
    done = {f["agent"] for f in s["findings"]}
    want = [n for n in _keywords(_pasted(s["question"])[1]) if n not in done and n != "log_lookup"]
    if s.get("rounds", 0) == 0 and want and s.get("route") != "alert" and s["focus"]["dataset"]:
        return {"extra": want, "rounds": 1}
    return {"extra": [], "rounds": s.get("rounds", 0) + 1}


def after_review(s: TeamState):
    return _send(s, s["extra"]) if s.get("extra") else "writer"


NUM_WORD = re.compile(r"(?<![\d:.,\-])(\d[\d,]*(?:\.\d+)?)\s*(?:×|x|%)?\s+([A-Za-z]+)")


def _stem(w):
    return w.lower().rstrip("s")


def label_problems(text: str, lines: list[str]) -> list[str]:
    """A number must keep the words it has in the findings: '1267 lines' may not become '1267 error lines'."""
    allowed = {}
    for line in lines:
        for m in NUM_WORD.finditer(line):
            after = re.findall(r"[A-Za-z]+", line[m.end(1):m.end(1) + 40])[:3]
            allowed.setdefault(m.group(1).replace(",", ""), set()).update(_stem(w) for w in after)
    bad = []
    for n, w in NUM_WORD.findall(text):
        n = n.replace(",", "")
        if n in allowed and not any(_stem(w).startswith(x) or x.startswith(_stem(w)) for x in allowed[n] if x):
            bad.append(f"'{n} {w}'")
    return bad


def _code_answer(findings):
    """Without the LLM (or when the gate blocks it): the specialists' own sentences, first lines first, at most 4."""
    order = sorted(findings, key=lambda f: list(SPECIALISTS).index(f["agent"]))
    picked = [f["lines"][0] for f in order if f["lines"]]
    picked += [f["lines"][1] for f in order if len(f["lines"]) > 1][:max(0, 4 - len(picked))]
    return " ".join(picked)[:1000]


def writer(s: TeamState) -> dict:
    q, findings, focus = s["question"], s.get("findings") or [], s["focus"]
    ev = list(dict.fromkeys([focus.get("anomaly_id")] + [i for f in findings for i in f["evidence_ids"]]))
    ev = [i for i in ev if i] if findings else []
    if not findings:                             # small talk
        text, by, gate = ("I am LogPulse. Ask me about any of the 6 systems: what happened, what is connected, "
                          "what is next, or what to do."), "rules", "no numbers"
    else:
        text, by, gate = _code_answer(findings), "rules", "code text"
        llm = get_llm("reasoning") if s.get("use_llm", True) else None
        if llm is not None:
            notes = "\n".join(f"[{f['title']}] " + " ".join(f["lines"]) for f in findings)
            if s.get("trigger") == "alert":
                q = ("Summarise this alert for the on-call engineer: what happened, what is connected, "
                     "what may happen next and what to do")
            prompt = ("You are LogPulse, advising an on-call engineer. Answer from these findings only.\n"
                      f"{notes}\n\nQuestion: {q}\n"
                      "At most 3 short sentences in plain English: answer the question first, then the most useful next fact. "
                      "Copy each number together with the words right after it exactly; never calculate or round. "
                      "Do not add anything the findings do not say; never write 'caused', 'causing' or 'because of'; say 'precedes and predicts' or 'came first'. Name action ids (like SSH-2) when you recommend. "
                      "If the findings do not cover something, say you could not see it. Do not repeat the question.")
            try:
                try:
                    draft = llm.with_structured_output(Written).invoke(mask_for_llm(prompt)).text.strip()
                except Exception:                # Ollama can fail once while it swaps models in GPU memory
                    draft = llm.with_structured_output(Written).invoke(mask_for_llm(prompt)).text.strip()
                lines = [l for f in findings for l in f["lines"]]
                bad = check_facts(draft, {"lines": lines, "facts": [f["facts"] for f in findings], "focus": focus})
                bad += label_problems(draft, lines) + (["says 'caused'"] if CAUSE.search(draft) else [])
                if draft and not bad:
                    text, by, gate = draft, "llm", "passed"
                else:
                    gate = f"blocked {bad[:4]} -> code text" if bad else "empty -> code text"
            except Exception as e:
                gate = f"LLM failed ({type(e).__name__}: {str(e)[:60]}) -> code text"
    if s.get("note"):                            # written by code, before whatever the team found
        text = f"{s['note']} {text}"
    msg = {"role": "assistant", "text": text, "evidence_ids": ev[:6], "findings": findings, "route": s.get("route"),
           "plan": [f["agent"] for f in findings], "written_by": by, "gate": gate, "focus": focus,
           "seconds": round(time.perf_counter() - s.get("t0", time.perf_counter()), 1),
           "model": model_name("reasoning") if by == "llm" else "rules", "at": time.strftime("%H:%M:%S")}
    return {"messages": [msg]}


def build(checkpointer=None):
    g = StateGraph(TeamState)
    g.add_node("supervisor", supervisor)
    g.add_node("specialist", specialist)
    g.add_node("review", review)
    g.add_node("writer", writer)
    g.add_edge(START, "supervisor")
    g.add_conditional_edges("supervisor", after_supervisor, ["specialist", "writer"])
    g.add_edge("specialist", "review")
    g.add_conditional_edges("review", after_review, ["specialist", "writer"])
    g.add_edge("writer", END)
    return g.compile(checkpointer=checkpointer)


_GRAPH = None


def graph():
    global _GRAPH
    if _GRAPH is None:
        config.RUNS_DIR.mkdir(parents=True, exist_ok=True)
        conn = sqlite3.connect(config.RUNS_DIR / "chats.sqlite", check_same_thread=False)
        _GRAPH = build(SqliteSaver(conn))
    return _GRAPH


def new_chat_id() -> str:
    return "chat-" + uuid.uuid4().hex[:8]


def history(chat_id: str) -> list[dict]:
    return graph().get_state({"configurable": {"thread_id": chat_id}}).values.get("messages", [])


def focus_of(chat_id: str) -> dict:
    return graph().get_state({"configurable": {"thread_id": chat_id}}).values.get("focus", {})


def stream(chat_id: str, question: str, trigger: str = "user", focus: dict | None = None, use_llm: bool = True):
    """Yields ("step", text) as the supervisor and each specialist finish, then ("done", the answer message)."""
    cfg = {"configurable": {"thread_id": chat_id}, "recursion_limit": 25}
    inp = {"question": question, "trigger": trigger, "focus_in": focus or {}, "use_llm": use_llm}
    for upd in graph().stream(inp, cfg, stream_mode="updates"):
        for node, val in upd.items():
            if node == "supervisor" and val.get("plan"):
                by = {"alert": "an alert, so all four", "llm": "the AI", "rules": "keywords", "log lines": "code: pasted log lines"}.get(val["route"], val["route"])
                yield "step", f"Supervisor ({by}) → {', '.join(TITLE[p] for p in val['plan'])}"
            elif node == "specialist":
                f = val["findings"][0]
                yield "step", f"{f['title']} done in {f['seconds']} s: {f['lines'][0] if f['lines'] else ''}"
                yield "finding", f
            elif node == "review" and val.get("extra"):
                yield "step", f"Review: one more look by {', '.join(TITLE[p] for p in val['extra'])}"
    yield "done", history(chat_id)[-1]


def ask(chat_id: str, question: str, trigger: str = "user", focus: dict | None = None, use_llm: bool = True) -> dict:
    last = None
    for kind, val in stream(chat_id, question, trigger, focus, use_llm):
        if kind == "done":
            last = val
    return last


def decide(chat_id: str, action: dict, decision: str, note: str = "") -> dict:
    """Approve / reject a proposed action. Nothing executes; the decision is saved and changes the next advice."""
    f = focus_of(chat_id)
    ev = [e["event_id"] for e in _timeline(f["dataset"], f["anomaly_id"])["events"]] if f.get("anomaly_id") else []
    return runbooks.record_decision(f.get("dataset", ""), f.get("anomaly_id", ""), ev, action, decision, note, by="chat")
