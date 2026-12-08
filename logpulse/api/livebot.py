"""Live HDFS assistant endpoints (/api/livebot/...), added to the existing web API.

Same routes as the second repo's backend/agents/team/api.py, written for Starlette. The bot (logpulse/livebot) is
imported on first use, so the rest of the website works even if its packages or HDFS files are missing.
"""
from __future__ import annotations

import json
import queue
import threading

from starlette.concurrency import run_in_threadpool
from starlette.requests import Request
from starlette.responses import JSONResponse, Response, StreamingResponse
from starlette.routing import Route


def _bot():
    from logpulse.livebot import detector, memory, runbook, service
    from logpulse.livebot.engine import ENGINE
    return ENGINE, service, detector, runbook, memory


def _json(data, status=200):
    return Response(json.dumps(data, default=str), status_code=status, media_type="application/json")


def _err(text, status=400):
    return JSONResponse({"detail": text}, status_code=status)


async def _body(request: Request) -> dict:
    try:
        b = await request.json()
    except json.JSONDecodeError:
        return {}
    return b if isinstance(b, dict) else {}


def _everything():
    engine, service, *_ = _bot()
    return {**engine.snapshot(), "chats": [service.summary(c) for c in list(service.CHATS.values())]}


async def events(request: Request):
    """Server-sent events: the replay, incidents and agents, as they happen."""
    engine, service, *_ = _bot()
    service.start()
    q = engine.subscribe()

    def stream():
        try:
            yield f"data: {json.dumps(_everything(), default=str)}\n\n"
            while True:
                try:
                    yield f"data: {json.dumps(q.get(timeout=10), default=str)}\n\n"
                except queue.Empty:
                    yield ": still here\n\n"
        finally:
            if q in engine.subscribers:
                engine.subscribers.remove(q)

    return StreamingResponse(stream(), media_type="text/event-stream", headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"})


async def control(request: Request):
    engine, service, *_ = _bot()
    service.start()
    b = await _body(request)
    action, value = b.get("action"), b.get("value")

    def run():
        if action == "start":
            engine.start()
        elif action == "pause":
            engine.pause()
        elif action == "reset":
            service.reset()
            engine.reset()
        elif action == "speed":
            engine.speed = max(1, min(int(value or 30), 300))
        elif action == "pause_on_alert":
            engine.pause_on_alert = bool(value)
        elif action == "skip":
            threading.Thread(target=engine.skip_to_next, daemon=True).start()

    if action not in ("start", "pause", "reset", "speed", "pause_on_alert", "skip"):
        return _err("unknown action")
    try:
        await run_in_threadpool(run)
    except FileNotFoundError as e:
        return _err(f"HDFS replay data is missing: {e.filename}", 503)
    return _json(_everything())


async def new_chat(request: Request):
    _, service, *_ = _bot()
    service.start()
    b = await _body(request)
    return _json(service.public(service.new_chat(str(b.get("title") or "New chat")[:80], "you", b.get("incident_id"))))


async def get_chat(request: Request):
    _, service, *_ = _bot()
    chat = service.CHATS.get(request.path_params["cid"])
    return _json(service.public(chat)) if chat else _err("no such chat", 404)


async def message(request: Request):
    engine, service, *_ = _bot()
    cid = request.path_params["cid"]
    if cid not in service.CHATS:
        return _err("no such chat", 404)
    text = str((await _body(request)).get("text", "")).strip()
    if not text or len(text) > 600:
        return _err("a question of 1 to 600 characters is needed")
    if engine.det is None:
        return _err("Start the log replay first, so there is something to look at.", 409)
    return _json({"turn": service.ask(cid, text)})


async def investigate(request: Request):
    engine, service, *_ = _bot()
    iid = request.path_params["iid"]
    if not engine.incident(iid):
        return _err("no such incident", 404)
    return _json(service.public(service.investigate(iid)))


async def decide(request: Request):
    engine, service, detector, runbook, _ = _bot()
    iid = request.path_params["iid"]
    if not engine.incident(iid):
        return _err("no such incident", 404)
    b = await _body(request)
    action = str(b.get("action", ""))[:300]
    if (b.get("decision") not in ("accepted", "rejected") or b.get("action_id") not in {a["id"] for a in runbook.load()}
            or b.get("problem") not in detector.TITLES):
        return _err("unknown action")
    service.decide(iid, action, b["decision"], b["action_id"], b["problem"])
    return _json({"ok": True})


async def forget(request: Request):
    engine, _, _, _, memory = _bot()
    memory.forget()
    for i in engine.incidents:
        i["decisions"] = []
        engine.publish({"type": "incident", "incident": engine.public(i), "what": "decision"})
    return _json({"ok": True})


routes = [
    Route("/api/livebot/events", events),
    Route("/api/livebot/control", control, methods=["POST"]),
    Route("/api/livebot/chats", new_chat, methods=["POST"]),
    Route("/api/livebot/chats/{cid}", get_chat),
    Route("/api/livebot/chats/{cid}/messages", message, methods=["POST"]),
    Route("/api/livebot/incidents/{iid}/investigate", investigate, methods=["POST"]),
    Route("/api/livebot/incidents/{iid}/decisions", decide, methods=["POST"]),
    Route("/api/livebot/decisions/forget", forget, methods=["POST"]),
]
