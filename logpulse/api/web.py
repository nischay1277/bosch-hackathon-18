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
  GET  /api/sample/{ds}?kind=alert|random  10 log lines to try;  POST /api/run10 {lines, system?}  the Milestone 3 chain on them
  GET  /api/llm                      which LLM runs where
  GET  /api/m3/{ds}/{alert}           Milestone 3 view: correlation, prediction, forecast check, 10 real log lines
"""
from __future__ import annotations

import json
import re
import threading
import time
from pathlib import Path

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
from logpulse.api.m1 import ROUTES as M1_ROUTES  # noqa: E402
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


UNIT = {"window": "5-minute windows", "node_window": "windows per node group (midplane)", "session": "block sessions (one per HDFS block)"}
DETAIL: dict[str, dict] = {}


def _detail(ds: str) -> dict:
    """Whole-log picture of one system: size, time span, alerts by severity, serious alerts over time, the latest one."""
    prof = json.loads((config.processed_dir(ds) / "profile.json").read_text(encoding="utf-8"))
    an = pd.read_parquet(config.processed_dir(ds) / "anomalies.parquet", columns=["anomaly_id", "start", "severity", "reason"])
    units = pd.read_parquet(config.processed_dir(ds) / "units.parquet", columns=["unit_type"])
    hi = an[an["severity"] == "High"].sort_values("start")
    lo, up = an["start"].min(), an["start"].max()
    days = max((up - lo).total_seconds() / 86400, 1 / 24)
    freq, word = ("W", "week") if days > 45 else ("D", "day") if days > 4 else ("h", "hour")
    ends = pd.Series(0, index=pd.DatetimeIndex([lo, up]))           # so quiet weeks at either end show as 0, not missing
    series = pd.concat([pd.Series(1, index=pd.DatetimeIndex(hi["start"])), ends]).resample(freq).sum()
    peak = series.idxmax() if series.max() > 0 else None
    last = hi.iloc[-1] if len(hi) else None
    sev = an["severity"].value_counts()
    cap = prof.get("max_lines")
    return {"system": ds, "name": NAME[ds][0], "sub": NAME[ds][1],
            "sliced": f"first {int(cap):,} lines of a larger file (read as a stream and stopped there)"
                      if cap and int(prof.get("lines_read") or 0) >= int(cap) else None,
            "lines": int(prof.get("lines_read") or 0), "from": str(prof.get("time_from", lo))[:16], "to": str(prof.get("time_to", up))[:16],
            "days": round(days, 1), "unit": UNIT.get(units["unit_type"].iloc[0], units["unit_type"].iloc[0]), "units": int(len(units)),
            "labelled": bool(prof.get("labelled")), "event_types": int(prof.get("templates_learned") or 0),
            "high": int(sev.get("High", 0)), "medium": int(sev.get("Medium", 0)), "low": int(sev.get("Low", 0)),
            "high_share": round(float(sev.get("High", 0)) / max(len(units), 1), 4),
            "per": word, "series": [{"t": str(t)[:10 if freq != "h" else 13], "n": int(n)} for t, n in series.items()],
            "peak": {"t": str(peak)[:10 if freq != "h" else 13], "n": int(series.max())} if peak is not None else None,
            "latest": {"anomaly_id": last.anomaly_id, "start": str(last.start)[:16], "plain": plain_reason(last.reason)} if last is not None else None}


async def system_detail(request: Request):
    ds = request.path_params["ds"]
    if ds not in ORDER:
        return _err("unknown system", 404)
    if ds not in DETAIL:
        DETAIL[ds] = await run_in_threadpool(_detail, ds)
    return _json(DETAIL[ds])


TRENDS: dict = {}


async def trends(request: Request):
    """Errors, warnings, timeouts and restarts over time (logpulse/detect/trends.py)."""
    ds = request.path_params["ds"]
    if ds not in ORDER:
        return _err("unknown system", 404)
    if ds not in TRENDS:
        from logpulse.detect.trends import trends as _trends
        TRENDS[ds] = await run_in_threadpool(_trends, ds)
    return _json(TRENDS[ds])


async def sample10(request: Request):
    """10 log lines to try: kind=alert (from a random serious alert) or kind=random (anywhere early in the log)."""
    from logpulse.agents import run10
    ds = request.path_params["ds"]
    if ds not in ORDER:
        return _err("unknown system", 404)
    kind = "random" if request.query_params.get("kind") == "random" else "alert"
    seed = request.query_params.get("seed")
    lines = await run_in_threadpool(run10.sample, ds, kind, 10, int(seed) if seed and seed.isdigit() else None)
    return _json({"system": ds, "kind": kind, "lines": lines})


def _live(lines: list[str], system: str | None):
    """The live page: every stage from run10.stream_all as it finishes, as server-sent events {stage, t, data}."""
    from logpulse.agents import run10
    t0 = time.perf_counter()

    def ev(stage, data):
        return "data: " + json.dumps({"stage": stage, "t": round(time.perf_counter() - t0, 2), "data": data}, default=str) + "\n\n"
    try:
        ds = None
        for stage, r in run10.stream_all(lines, system):
            if stage == "done":
                continue
            if stage == "read":
                ds = r["system"]
            if stage == "profile":
                r = {"name": NAME[ds][0], **r}
            yield ev(stage, r)
        yield ev("done", {"seconds": round(time.perf_counter() - t0, 1)})
    except Exception as e:
        yield ev("error", f"{type(e).__name__}: {str(e)[:200]}")


async def live(request: Request):
    """POST {lines, system?}: stream every stage from raw lines to a recommendation (Milestone 1 -> 3)."""
    b = await request.json()
    lines = b.get("lines") or []
    if isinstance(lines, str):
        lines = lines.splitlines()
    lines = [str(l)[:2000] for l in lines if str(l).strip()][:20]
    if not lines:
        return _err("paste at least one log line")
    return StreamingResponse(_live(lines, b.get("system")), media_type="text/event-stream")


async def run_lines(request: Request):
    """Run the Milestone 3 chain on pasted lines: parser, log analysis, correlation, prediction, forecasting, recommendation."""
    from logpulse.agents import run10
    b = await request.json()
    lines = b.get("lines") or []
    if isinstance(lines, str):
        lines = lines.splitlines()
    lines = [str(l)[:2000] for l in lines if str(l).strip()][:20]
    if not lines:
        return _err("paste at least one log line")
    try:
        return _json(await run_in_threadpool(run10.run, lines, b.get("system"),
                                             "log_analysis" if b.get("upto") == "log_analysis" else None))
    except Exception as e:
        return _err(f"{type(e).__name__}: {str(e)[:200]}", 500)


LLM_INFO = {
    "runtime": "Ollama, on this laptop (RTX 3050). No API key, no data leaves the machine.",
    "models": [
        {"model": "qwen2.5:7b", "role": "reasoning", "used_for": "chatbot supervisor (who answers) and writer (the 3-sentence answer); incident agents"},
        {"model": "llama3.2", "role": "fast", "used_for": "parser agent, orchestrator, log analysis agent, naming event types"},
    ],
    "groq": "Groq: used for the single-dataset chatbot (the HDFS live assistant); not installed in this 6-system build.",
    "no_llm": "Correlation, prediction, forecasting and the 10-line run are code and models only: the LLM never makes a number.",
}


async def llm_info(request: Request):
    return _json({**LLM_INFO, "configured": model_name("reasoning") if _llm_on() else "none (rules)"})


async def examples(request: Request):
    p = Path(__file__).resolve().parents[2] / "docs" / "demo_examples.json"      # written by python -m logpulse.eval.demo_examples
    if not p.exists():
        return _err("Run: python -m logpulse.eval.demo_examples", 404)
    return _json(json.loads(p.read_text(encoding="utf-8")))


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


def _new(title: str, by: str = "you", cid: str | None = None) -> dict:
    cid = cid or team.new_chat_id()
    CHATS[cid] = {"id": cid, "title": title[:80], "by": by, "busy": False, "steps": [], "partial": [], "error": None,
                  "decisions": {}, "focus": {}, "created": time.time()}
    return CHATS[cid]


def _chat(cid: str) -> dict | None:
    """The chat entry; after a server restart it is rebuilt from its saved history in runs/chats.sqlite."""
    if cid in CHATS:
        return CHATS[cid]
    if not re.fullmatch(r"chat-[0-9a-f]{8}", cid or ""):
        return None
    msgs = team.history(cid)
    first = next((m["text"] for m in msgs if m.get("role") == "user"), "New chat")
    c = _new(first[:60], "alert" if first.startswith("Investigate the alert") else "you", cid)
    c["focus"] = team.focus_of(cid) if msgs else {}
    return c


async def list_chats(request: Request):
    return _json([_public(c) for c in sorted(CHATS.values(), key=lambda c: -c["created"])])


async def new_chat(request: Request):
    body = await request.json() if await request.body() else {}
    return _json(_public(_new(str(body.get("title") or "New chat"), str(body.get("by") or "you"))))


async def get_chat(request: Request):
    c = _chat(request.path_params["cid"])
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
    text = str(b.get("text", "")).strip()[:4000]   # room for up to 20 pasted log lines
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
    c = _chat(request.path_params["cid"])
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


def _plots(ds: str, an: dict, chain: list, forecast: list, where: str) -> dict:
    """Data for the three Milestone 3 plots. Counts come from events.parquet, risk from risk.parquet: nothing is made up."""
    from logpulse.xai.causal import _series, _tid
    s, e = pd.Timestamp(an["start"]), pd.Timestamp(an["end"])
    out = {"pair": None, "risk": None, "after": None}
    if chain:                                                      # 1. A and B per minute around the alert
        l = chain[0]
        lo, hi = s - pd.Timedelta(minutes=60), e + pd.Timedelta(minutes=60)
        w = _series(ds, [_tid(l["cause"]), _tid(l["effect"])], lo, hi, where)
        out["pair"] = {"a": l["cause_name"], "b": l["effect_name"], "lag_min": l["lag_min"],
                       "rows": [{"t": str(t)[11:16], "a": int(r[_tid(l["cause"])]), "b": int(r[_tid(l["effect"])])} for t, r in w.iterrows()],
                       "alert_from": str(s)[11:16], "alert_to": str(e)[11:16]}
    rp = config.processed_dir(ds) / "risk.parquet"                 # 2. risk score over the day around the alert
    if ds != "hdfs" and rp.exists():
        r = pd.read_parquet(rp)
        tcol = "slot" if "slot" in r.columns else "start"
        r = r[(r[tcol] >= e - pd.Timedelta(hours=12)) & (r[tcol] <= e + pd.Timedelta(hours=12))]
        out["risk"] = {"rows": [{"t": str(x[tcol])[5:16], "risk": round(float(x["risk"]), 4), "band": str(x["band"]),
                                 "alert": bool(x.get("alert_now", False))} for _, x in r.iterrows()],
                       "alert_at": str(e)[5:16], "labelled": "alert_now" in r.columns}
    if forecast and ds != "hdfs":                                  # 3. the watched event after the alert, with the forecast window
        came = [x for x in forecast if x["appeared"]]               # same pick as eval/demo_examples: came true, rarest otherwise
        pick = min(came, key=lambda x: x["base_rate"] if x["base_rate"] is not None else 1) if came else forecast[0]
        f = next(x for x in chain if x["effect_name"] == pick["effect_name"] and x["cause_name"] == pick["cause_name"])
        within = pick["within_min"]
        w = _series(ds, [_tid(f["effect"])], e - pd.Timedelta(minutes=30), e + pd.Timedelta(minutes=within + 30), where)
        out["after"] = {"event": f["effect_name"], "within_min": within, "alert_end": str(e)[11:16],
                        "window_to": str(e + pd.Timedelta(minutes=within))[11:16],
                        "rows": [{"t": str(t)[11:16], "n": int(v)} for t, v in w[_tid(f["effect"])].items()]}
    return out


def _model_card(ds: str) -> dict:
    """How the risk model was built and tested, straight from artifacts/<ds>/predictor.json."""
    from logpulse.common.config import artifacts_dir
    pj = artifacts_dir(ds) / "predictor.json"
    meta = json.loads(pj.read_text(encoding="utf-8")) if pj.exists() else {}
    card = {"kind": meta.get("kind"), "how": meta.get("how")}
    if "horizons" in meta:
        h = meta["horizons"][str(meta["default_horizon_min"])]
        card.update(horizon_min=meta["default_horizon_min"], chosen=h["chosen"], val_pr_auc=h["val_pr_auc"], test=h["test"],
                    lead=h.get("lead_time_test"), slot_minutes=meta.get("slot_minutes"))
    else:
        card.update(high_threshold=meta.get("high_threshold"), medium_threshold=meta.get("medium_threshold"))
    return card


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
    return {"system": ds, "name": NAME[ds][0], "scope": label, "plots": _plots(ds, an, chain, forecast, where),
            "alert": {"anomaly_id": aid, "start": an["start"], "end": an["end"], "severity": an["severity"],
                      "plain": plain_reason(an["reason"]), "reason": an["reason"]},
            "correlation": {"lines": corr["lines"], "links": [{k: l.get(k) for k in keep} for l in chain],
                            "rejected": len(out["rejected_links"]), "rule": team.RULE,
                            "order": [{"name": e["name"], "first_seen": e["first_seen"]} for e in corr["facts"]["order"]]},
            "prediction": {"lines": [x for x in pred["lines"] if not x.startswith(("Watch for", "No tested link"))],
                           "risk": pred["facts"].get("risk") or {}, "hdfs": ds == "hdfs",
                           "at_alert": risk_now(ds, at=an["end"]) if ds != "hdfs" else {}, "how": _model_card(ds)},
            "forecast": {"lines": [x for x in pred["lines"] if x.startswith(("Watch for", "No tested link"))], "checks": forecast},
            "ten_lines": _ten_lines(ds, tl, chain[0] if chain else None, where)}


def _graph(ds: str, aid: str, with_lines: bool) -> dict:
    """Evidence graph of one alert: kept links as edges, event types as nodes, root-cause ranking (xai/rootcause.py)."""
    from logpulse.xai.rootcause import rank
    tl, out = team._timeline(ds, aid), team._links(ds, aid)
    g = rank(out["chain"], tl["events"])
    an = tl["anomaly"]
    g.update(system=ds, name=NAME[ds][0], rejected=len(out["rejected_links"]),
             alert={"anomaly_id": aid, "start": an["start"], "end": an["end"], "severity": an["severity"],
                    "plain": plain_reason(an["reason"]), "evidence_ids": an.get("evidence_ids", [])})
    if with_lines:                               # the first raw line of each event type in the alert window (one archive pass)
        from logpulse.ingest.archive import LineReader
        nos = {x["id"]: int(str(x["first_line"]).rsplit(":", 1)[-1]) for x in g["nodes"] if x.get("first_line")}
        got = LineReader(config.DATASETS[ds]).fetch(set(nos.values()))
        for x in g["nodes"]:
            x["first_text"] = got.get(nos.get(x["id"]))
    return g


async def graph(request: Request):
    ds, aid = request.path_params["ds"], request.path_params["aid"]
    if ds not in ORDER:
        return _err("unknown system", 404)
    lines = request.query_params.get("lines") == "1"
    key = ("graph", ds, aid, lines)
    if key not in M3:
        try:
            M3[key] = await run_in_threadpool(_graph, ds, aid, lines)
        except Exception as e:
            return _err(f"{type(e).__name__}: {str(e)[:200]}", 500)
    return _json(M3[key])


async def explain(request: Request):
    """SHAP + counterfactual for one alert (logpulse/xai/explain.py)."""
    ds, aid = request.path_params["ds"], request.path_params["aid"]
    if ds not in ORDER:
        return _err("unknown system", 404)
    key = ("explain", ds, aid)
    if key not in M3:
        try:
            from logpulse.xai.explain import explain as _explain
            M3[key] = await run_in_threadpool(_explain, ds, aid)
        except KeyError as e:
            return _err(str(e), 404)
        except Exception as e:
            return _err(f"{type(e).__name__}: {str(e)[:200]}", 500)
    return _json(M3[key])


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
    c = _chat(request.path_params["cid"])
    if not c:
        return _err("no such chat", 404)
    got = _start(c, await request.json())
    if isinstance(got, JSONResponse):
        return got
    threading.Thread(target=_run, args=(c, *got), daemon=True).start()     # alerts opened from the alerts page; the chat polls
    return _json(_public(c))


async def decide(request: Request):
    c = _chat(request.path_params["cid"])
    if not c:
        return _err("no such chat", 404)
    b = await request.json()
    if b.get("decision") not in ("approve", "reject") or not isinstance(b.get("action"), dict):
        return _err("decision must be approve or reject, with the action")
    row = team.decide(c["id"], b["action"], b["decision"], str(b.get("note", ""))[:200])
    c["decisions"][b["action"].get("action_id", "?")] = b["decision"]
    return _json({"ok": True, "saved": row})


from logpulse.api.livebot import routes as livebot_routes  # noqa: E402  (live HDFS assistant)

app = Starlette(routes=[
    Route("/api/health", health), Route("/api/systems", systems), Route("/api/alerts/{ds}", alerts),
    Route("/api/systems/{ds}", system_detail), Route("/api/trends/{ds}", trends), Route("/api/examples", examples),
    Route("/api/sample/{ds}", sample10), Route("/api/run10", run_lines, methods=["POST"]), Route("/api/live", live, methods=["POST"]), Route("/api/llm", llm_info),
    Route("/api/chats", list_chats, methods=["GET"]), Route("/api/chats", new_chat, methods=["POST"]),
    Route("/api/chats/{cid}", get_chat), Route("/api/chats/{cid}/messages", message, methods=["POST"]),
    Route("/api/chats/{cid}/decisions", decide, methods=["POST"]),
    Route("/api/chats/{cid}/stream", stream, methods=["POST"]), Route("/api/m3/{ds}/{aid}", m3), Route("/api/graph/{ds}/{aid}", graph),
    Route("/api/explain/{ds}/{aid}", explain),
    *M1_ROUTES,                                   # Milestone 1 dashboard (OpenStack + HDFS), logpulse/api/m1.py
    *livebot_routes,
])

# The built React site (web/dist, made by `npm run build` or the Docker image) is served at / when present, so one
# process serves both the API and the site. In development Vite serves the site on :5173 instead.
SITE = Path(__file__).resolve().parents[2] / "web" / "dist"
if SITE.is_dir():
    from starlette.routing import Mount  # noqa: E402
    from starlette.staticfiles import StaticFiles  # noqa: E402
    app.router.routes.append(Mount("/", app=StaticFiles(directory=SITE, html=True), name="site"))

if __name__ == "__main__":
    import os
    import uvicorn
    # 127.0.0.1 on the laptop; the Docker image sets LOGPULSE_HOST=0.0.0.0 and compose publishes it on 127.0.0.1 only
    uvicorn.run(app, host=os.environ.get("LOGPULSE_HOST", "127.0.0.1"), port=8010, log_level="warning")
