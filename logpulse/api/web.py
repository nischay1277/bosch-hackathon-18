"""JSON API for the React dashboard in web/ (version B of the UI). Same backend as the Streamlit app.

Run:  .venv\\Scripts\\python -m logpulse.api.web        -> http://127.0.0.1:8010/api/...
Then: cd web && npm run dev                              -> http://127.0.0.1:5173

Endpoints (all read-only except chat messages and approve/reject, which go through the same code as Streamlit):
  GET  /api/health                    which model writes the answers
  GET  /api/systems                   risk per system (chat.risk_overview)
  GET  /api/alerts/{ds}               serious alerts of one system, spread over the whole log
  GET  /api/chats                     chats opened in this server run
  POST /api/chats                     new chat {title?}
  GET  /api/chats/{id}                messages + live steps while the team is working
  POST /api/chats/{id}/messages       {text, trigger?, dataset?, anomaly_id?, use_llm?} -> runs the team in a thread
  POST /api/chats/{id}/decisions      {action, decision: approve|reject} -> runbooks.record_decision (nothing executes)
  POST /api/chats/{id}/stream         same body as messages; server-sent events: step, finding (per specialist), done
  GET  /api/m3/{ds}/{alert}           Milestone 3 view: correlation, prediction, forecast check, 10 real log lines
"""
from __future__ import annotations

import json
import threading
import time

import duckdb
import pandas as pd
from dotenv import load_dotenv

load_dotenv()

from starlette.applications import Starlette  # noqa: E402
from starlette.concurrency import run_in_threadpool  # noqa: E402
from starlette.requests import Request  # noqa: E402
from starlette.responses import JSONResponse, StreamingResponse  # noqa: E402
from starlette.routing import Route  # noqa: E402

from logpulse.agents import chat, team  # noqa: E402
from logpulse.agents.llm import get_llm, model_name  # noqa: E402
from logpulse.common import config  # noqa: E402
from logpulse.detect.predict import risk_now  # noqa: E402
from logpulse.ui.theme import NAME, PLAIN_BAND, plain_reason  # noqa: E402  (pure functions, no Streamlit calls)

ORDER = ["openssh", "bgl", "hdfs", "proxifier", "healthapp", "windows"]
DEMO_ALERT = {"openssh": "A-bd751967d5c3e51c"}
CHATS: dict[str, dict] = {}            # chat list for this server run; the messages themselves live in runs/chats.sqlite
RUN = threading.Lock()                 # one team run at a time: the local model answers one question at a time anyway


def _json(data, status=200):
    return JSONResponse(data, status_code=status)


def _err(text, status=400):
    return JSONResponse({"detail": text}, status_code=status)


def _llm_on() -> bool:
    return get_llm("reasoning") is not None


def _public(c: dict) -> dict:
    return {k: c[k] for k in ("id", "title", "by", "busy", "steps", "partial", "error", "decisions", "focus")}


async def health(request: Request):
    return _json({"llm": model_name("reasoning") if _llm_on() else "rules (no model set)", "systems": len(ORDER)})


async def systems(request: Request):
    ro = chat.risk_overview()
    rows = [{**r, "name": NAME[r["system"]][0], "sub": NAME[r["system"]][1],
             "band_plain": PLAIN_BAND.get(r["risk_band_now"], r["risk_band_now"])} for r in ro["systems"]]
    return _json({"systems": rows, "most_at_risk": ro["most_at_risk"], "note": ro["note"]})


async def alerts(request: Request):
    ds = request.path_params["ds"]
    if ds not in ORDER:
        return _err("unknown system", 404)
    an = pd.read_parquet(config.processed_dir(ds) / "anomalies.parquet",
                         columns=["anomaly_id", "start", "severity", "reason", "detectors"])
    hi = an[an["severity"] == "High"]
    pool = (hi if len(hi) else an).sort_values("start")
    pool = pool.iloc[::max(1, len(pool) // 40)].head(40)          # spread over the whole log, at most 40 (same as Streamlit)
    rows = [{"anomaly_id": r.anomaly_id, "start": str(r.start), "severity": r.severity, "detectors": list(r.detectors),
             "plain": plain_reason(r.reason), "reason": str(r.reason)[:160]} for r in pool.itertuples()]
    demo = DEMO_ALERT.get(ds)
    rows.sort(key=lambda r: r["anomaly_id"] != demo)              # the rehearsed demo alert first
    return _json({"system": ds, "name": NAME[ds][0], "total_high": int(len(hi)), "alerts": rows})


def _new(title: str, by: str = "you") -> dict:
    cid = team.new_chat_id()
    CHATS[cid] = {"id": cid, "title": title[:80], "by": by, "busy": False, "steps": [], "partial": [], "error": None,
                  "decisions": {}, "focus": {}, "created": time.time()}
    return CHATS[cid]


async def list_chats(request: Request):
    return _json([_public(c) for c in sorted(CHATS.values(), key=lambda c: -c["created"])])


async def new_chat(request: Request):
    body = await request.json() if await request.body() else {}
    return _json(_public(_new(str(body.get("title") or "New chat"), str(body.get("by") or "you"))))


async def get_chat(request: Request):
    c = CHATS.get(request.path_params["cid"])
    if not c:
        return _err("no such chat", 404)
    return _json({**_public(c), "messages": team.history(c["id"])})


def _events_of(c: dict, text: str, trigger: str, focus: dict | None, use_llm: bool):
    """Runs the team and yields each event as it happens: step text, each specialist's finding, the final answer."""
    with RUN:
        try:
            for kind, val in team.stream(c["id"], text, trigger, focus, use_llm):
                if kind == "step":
                    c["steps"].append(val)
                elif kind == "finding":
                    c["partial"].append(val)
                yield kind, val
            c["focus"] = team.focus_of(c["id"])
        except Exception as e:                                     # shown in the UI, never swallowed
            c["error"] = f"{type(e).__name__}: {str(e)[:200]}"
            yield "error", c["error"]
        finally:
            c["busy"] = False


def _run(c: dict, text: str, trigger: str, focus: dict | None, use_llm: bool):
    for _ in _events_of(c, text, trigger, focus, use_llm):
        pass


def _start(c: dict, b: dict):
    """Checks a question; returns (text, trigger, focus, use_llm) or an error response."""
    if c["busy"]:
        return _err("The team is still working on the last question.", 409)
    text = str(b.get("text", "")).strip()[:600]
    if not text:
        return _err("empty question")
    trigger = "alert" if b.get("trigger") == "alert" else "user"
    focus = {"dataset": b["dataset"], "anomaly_id": b.get("anomaly_id", "")} if b.get("dataset") in ORDER else None
    if c["title"] == "New chat":
        c["title"] = text[:60]
    c.update(busy=True, steps=[], partial=[], error=None)
    return text, trigger, focus, bool(b.get("use_llm", True)) and _llm_on()


async def stream(request: Request):
    """Server-sent events while the team works: {type: step|finding|done|error, ...}. Used by the chat box."""
    c = CHATS.get(request.path_params["cid"])
    if not c:
        return _err("no such chat", 404)
    got = _start(c, await request.json())
    if isinstance(got, JSONResponse):
        return got

    def sse():
        for kind, val in _events_of(c, *got):
            yield f"data: {json.dumps({'type': kind, 'data': val}, default=str)}\n\n"

    return StreamingResponse(sse(), media_type="text/event-stream", headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"})


# ------------------------------------------------------------------ Milestone 3 view: correlation, prediction, forecasting
M3: dict[tuple, dict] = {}


def _ten_lines(ds: str, tl: dict, link: dict | None, where: str) -> dict:
    """10 real log lines that show one tested link: 5 of the event that came first (A), then 5 of the one it predicts (B)."""
    from logpulse.ingest.archive import LineReader
    from logpulse.xai.timeline import _events
    an = tl["anomaly"]
    if link:
        a, b = link["cause"], link["effect"]
    else:                                                          # no link passed: the two busiest event types
        top = sorted(tl["events"], key=lambda e: -e["during"])[:2] + [None, None]
        a, b = (top[0] or {}).get("event_id"), (top[1] or {}).get("event_id")
    if not a:
        return {"link": None, "lines": [], "raw": False}
    span = "TRUE" if ds == "hdfs" else (f"ts >= TIMESTAMP '{an['start']}' - INTERVAL 60 MINUTE "
                                        f"AND ts < TIMESTAMP '{an['end']}' + INTERVAL 60 MINUTE")
    con = duckdb.connect()
    q = lambda tid, extra: con.execute(f"""SELECT line_no, ts, component, template_id FROM read_parquet('{_events(ds)}')
                                           WHERE template_id = {tid} AND {span} AND {where} {extra} ORDER BY ts, line_no LIMIT 5""").df()
    da = q(int(a[1:]), "")
    db = q(int(b[1:]), f"AND ts >= TIMESTAMP '{da['ts'].min()}'" if b and len(da) else "") if b else pd.DataFrame()
    rows = pd.concat([da.assign(role="A"), db.assign(role="B")]).sort_values(["ts", "line_no"])
    names = {e["event_id"]: e["name"] for e in tl["events"]}
    raw, ok = {}, False
    if len(rows) and rows["line_no"].max() <= 2_000_000:           # one forward pass over the archive; skipped on the 11M-line HDFS file
        raw, ok = LineReader(config.DATASETS[ds]).fetch(set(int(n) for n in rows["line_no"])), True
    tpl = pd.read_parquet(config.processed_dir(ds) / "templates.parquet", columns=["template_id", "text"]).set_index("template_id")["text"]
    lines = [{"line_no": int(r.line_no), "ts": str(r.ts), "component": r.component, "role": r.role,
              "event": names.get(f"T{int(r.template_id)}", f"T{int(r.template_id)}"),
              "text": raw.get(int(r.line_no)) or str(tpl.get(r.template_id, ""))} for r in rows.itertuples()]
    return {"link": link, "a": a, "b": b, "a_name": names.get(a, a), "b_name": names.get(b, b) if b else None,
            "lines": lines, "raw": ok}


def _m3(ds: str, aid: str) -> dict:
    from logpulse.xai.causal import next_appearance
    from logpulse.xai.timeline import scope_of
    tl, out = team._timeline(ds, aid), team._links(ds, aid)
    an, chain = tl["anomaly"], out["chain"]
    where, label = scope_of(ds, an["unit_id"])
    corr, pred = team.correlation(ds, aid), team.prediction(ds, aid)
    names = {e["event_id"] for e in tl["events"]}
    forecast = []
    for l in [l for l in chain if l["cause"] in names][:3]:        # the Prediction agent's watch list, checked against the log after the alert
        within = min(60, int(l["lag_min"] or 1) + 10)
        r = next_appearance(ds, l["effect"], an["end"], within, where) if ds != "hdfs" else {}
        forecast.append({"cause_name": l["cause_name"], "effect_name": l["effect_name"], "within_min": within,
                         "appeared": r.get("appeared"), "first_at": r.get("first_at"), "base_rate": r.get("base_rate")})
    keep = ("cause", "effect", "cause_name", "effect_name", "lag_min", "lift", "p_value", "method", "agent_why", "proposed_by")
    return {"system": ds, "name": NAME[ds][0], "scope": label,
            "alert": {"anomaly_id": aid, "start": an["start"], "end": an["end"], "severity": an["severity"],
                      "plain": plain_reason(an["reason"]), "reason": an["reason"]},
            "correlation": {"lines": corr["lines"], "links": [{k: l.get(k) for k in keep} for l in chain],
                            "rejected": len(out["rejected_links"]), "rule": team.RULE,
                            "order": [{"name": e["name"], "first_seen": e["first_seen"]} for e in corr["facts"]["order"]]},
            "prediction": {"lines": [x for x in pred["lines"] if not x.startswith(("Watch for", "No tested link"))],
                           "risk": pred["facts"].get("risk") or {}, "hdfs": ds == "hdfs",
                           "at_alert": risk_now(ds, at=an["end"]) if ds != "hdfs" else {}},
            "forecast": {"lines": [x for x in pred["lines"] if x.startswith(("Watch for", "No tested link"))], "checks": forecast},
            "ten_lines": _ten_lines(ds, tl, chain[0] if chain else None, where)}


async def m3(request: Request):
    ds, aid = request.path_params["ds"], request.path_params["aid"]
    if ds not in ORDER:
        return _err("unknown system", 404)
    if (ds, aid) not in M3:
        try:
            M3[(ds, aid)] = await run_in_threadpool(_m3, ds, aid)
        except Exception as e:
            return _err(f"{type(e).__name__}: {str(e)[:200]}", 500)
    return _json(M3[(ds, aid)])


async def message(request: Request):
    c = CHATS.get(request.path_params["cid"])
    if not c:
        return _err("no such chat", 404)
    got = _start(c, await request.json())
    if isinstance(got, JSONResponse):
        return got
    threading.Thread(target=_run, args=(c, *got), daemon=True).start()     # alerts opened from the alerts page; the chat polls
    return _json(_public(c))


async def decide(request: Request):
    c = CHATS.get(request.path_params["cid"])
    if not c:
        return _err("no such chat", 404)
    b = await request.json()
    if b.get("decision") not in ("approve", "reject") or not isinstance(b.get("action"), dict):
        return _err("decision must be approve or reject, with the action")
    row = team.decide(c["id"], b["action"], b["decision"], str(b.get("note", ""))[:200])
    c["decisions"][b["action"].get("action_id", "?")] = b["decision"]
    return _json({"ok": True, "saved": row})


app = Starlette(routes=[
    Route("/api/health", health), Route("/api/systems", systems), Route("/api/alerts/{ds}", alerts),
    Route("/api/chats", list_chats, methods=["GET"]), Route("/api/chats", new_chat, methods=["POST"]),
    Route("/api/chats/{cid}", get_chat), Route("/api/chats/{cid}/messages", message, methods=["POST"]),
    Route("/api/chats/{cid}/decisions", decide, methods=["POST"]),
    Route("/api/chats/{cid}/stream", stream, methods=["POST"]), Route("/api/m3/{ds}/{aid}", m3),
])

if __name__ == "__main__":
    import uvicorn
    uvicorn.run(app, host="127.0.0.1", port=8010, log_level="warning")
