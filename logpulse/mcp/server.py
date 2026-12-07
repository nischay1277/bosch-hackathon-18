"""LogPulse MCP server: the same read tools the agents use, for any MCP client (stdio transport).

Run:   python -m logpulse.mcp.server          (from the repo root; or give this file's full path)
Client config (e.g. an MCP host's JSON):  {"command": "<repo>/.venv/Scripts/python.exe", "args": ["<repo>/logpulse/mcp/server.py"]}

Written on the protocol itself (JSON-RPC 2.0, one message per line on stdin/stdout) so it needs no extra
package. What it does: initialize, ping, tools/list, tools/call. Guardrails:
- read-only: tools read Parquet / JSON; only investigate_incident writes, and only to runs/ (agent checkpoints);
- no tool can approve or run an action: approvals happen in the dashboard (human in the loop);
- IPs and hostnames are masked in every result (hard rule 8: the client may be a hosted LLM);
- a bad dataset or id returns isError with a reason, never a crash.
"""
from __future__ import annotations

import json
import sys
import traceback
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

PROTOCOLS = ("2025-06-18", "2025-03-26", "2024-11-05")
SERVER = {"name": "logpulse", "title": "LogPulse log intelligence", "version": "0.3.0"}
SYSTEMS = ["hdfs", "bgl", "openssh", "proxifier", "healthapp", "windows"]
INSTRUCTIONS = ("Tools over six log systems (hdfs, bgl, openssh, proxifier, healthapp, windows). Start with "
                "risk_overview or detect, then explain / causal_graph / predict / search_runbooks on one anomaly. "
                "Every number comes from the tools. Links mean 'A precedes and predicts B', not proof of cause. "
                "Actions are proposals: a human approves them in the LogPulse dashboard.")

_DS = {"type": "string", "enum": SYSTEMS, "description": "which log system"}
_AID = {"type": "string", "description": "anomaly id, e.g. A-bd751967d5c3e51c (from detect or risk_overview)"}


def _schema(props: dict, required: list[str]) -> dict:
    return {"type": "object", "properties": props, "required": required, "additionalProperties": False}


TOOLS = [
    {"name": "risk_overview", "title": "Risk per system now",
     "description": "Risk band per system now and High anomalies in the last day vs that system's usual day. "
                    "Risk is validated on BGL only; other systems use an unsupervised trend (marked).",
     "inputSchema": _schema({}, [])},
    {"name": "profile", "title": "System profile",
     "description": "Size, time range, labels and detection quality (real-label F1 or synthetic detection rate) of one system.",
     "inputSchema": _schema({"dataset": _DS}, ["dataset"])},
    {"name": "detect", "title": "Detected anomalies",
     "description": "Latest High anomalies found by the frozen detectors for one system (read-only; detection is not rerun).",
     "inputSchema": _schema({"dataset": _DS, "limit": {"type": "integer", "minimum": 1, "maximum": 50, "default": 5}}, ["dataset"])},
    {"name": "get_evidence", "title": "Evidence by id",
     "description": "Evidence behind a finding: raw log lines (file + line numbers), templates, window stats, SHAP, "
                    "counterfactual. Give an evidence id (E-...) or an anomaly id (A-...) for all of its evidence.",
     "inputSchema": _schema({"dataset": _DS, "id": {"type": "string"}}, ["dataset", "id"])},
    {"name": "explain", "title": "Explain an anomaly",
     "description": "What happened in one anomaly: event types ordered in time, how often each appeared vs its normal level.",
     "inputSchema": _schema({"dataset": _DS, "anomaly_id": _AID}, ["dataset", "anomaly_id"])},
    {"name": "causal_graph", "title": "Lagged links in an anomaly",
     "description": "Tests event pairs of one anomaly with a Granger F-test + follow-rate lift on the week before it. "
                    "A kept link means 'cause precedes and predicts effect' (p < 0.01, lift >= 1.5), not proof of cause.",
     "inputSchema": _schema({"dataset": _DS, "anomaly_id": _AID}, ["dataset", "anomaly_id"])},
    {"name": "predict", "title": "Risk now",
     "description": "Risk band now for one system with how it was measured (BGL: tested on real labels; others: "
                    "unsupervised trend, NOT validated; HDFS: sessions, no time-based risk).",
     "inputSchema": _schema({"dataset": _DS}, ["dataset"])},
    {"name": "search_runbooks", "title": "Search runbooks",
     "description": "BM25 search over the team's runbooks for this system; abstains when the match is weak. If the "
                    "query matches nothing, searches with the event names of the latest High anomaly.",
     "inputSchema": _schema({"dataset": _DS, "query": {"type": "string"}}, ["dataset", "query"])},
    {"name": "investigate_incident", "title": "Run the incident agents",
     "description": "Hands one anomaly to the incident team (Correlation, Prediction, Advisor agents + Critic). "
                    "Proposed actions wait for a human in the dashboard; this tool cannot approve anything. "
                    "use_llm=false runs the rules path in about 2 s; true uses the local LLM (about a minute).",
     "inputSchema": _schema({"dataset": _DS, "anomaly_id": _AID, "use_llm": {"type": "boolean", "default": False}},
                            ["dataset", "anomaly_id"])},
]
_BY_NAME = {t["name"]: t for t in TOOLS}


class ToolError(Exception):
    """A problem with the arguments or the data: returned to the client as isError, not a protocol error."""


def _anomaly_ok(ds: str, aid: str) -> None:
    import pandas as pd
    from logpulse.common import config
    a = pd.read_parquet(config.processed_dir(ds) / "anomalies.parquet", columns=["anomaly_id"])
    if aid not in set(a["anomaly_id"]):
        raise ToolError(f"no anomaly {aid!r} in {ds}; use detect or risk_overview to list real ids")


def _get_evidence(ds: str, ident: str) -> dict:
    import pandas as pd
    from logpulse.common import config
    ev = pd.read_parquet(config.processed_dir(ds) / "evidence.parquet")
    rows = ev[ev["evidence_id"] == ident]
    if rows.empty and ident.startswith("A-"):
        a = pd.read_parquet(config.processed_dir(ds) / "anomalies.parquet", columns=["anomaly_id", "evidence_ids"])
        hit = a[a["anomaly_id"] == ident]
        if len(hit):
            rows = ev[ev["evidence_id"].isin(list(hit.iloc[0]["evidence_ids"]))]
    if rows.empty:
        raise ToolError(f"no evidence or anomaly {ident!r} in {ds}")
    return {"system": ds, "id": ident, "evidence": [{"evidence_id": r.evidence_id, "kind": r.kind, "ref": str(r.ref),
                                                     "summary": str(r.summary)[:1500]} for r in rows.itertuples()][:20]}


def _causal_graph(ds: str, aid: str) -> dict:
    from logpulse.agents.incident import n_correlation
    from logpulse.xai.timeline import incident_timeline, scope_of
    tl = incident_timeline(ds, aid)
    where, _ = scope_of(ds, tl["anomaly"]["unit_id"])
    out = n_correlation({"dataset": ds, "timeline": tl, "where": where, "use_llm": False})
    keep = ("cause", "effect", "cause_name", "effect_name", "lag_min", "p_value", "lift", "follow_rate", "base_rate", "scope")
    return {"system": ds, "anomaly_id": aid, "method": "Granger F-test (1-min counts, 168 h before) + follow-rate lift",
            "links": [{k: l.get(k) for k in keep} | {"reads": f"{l['cause_name']} precedes and predicts {l['effect_name']}"}
                      for l in out["chain"]],
            "rejected": [{"cause": l["cause"], "effect": l["effect"], "why": l.get("critic", "")} for l in out["rejected_links"]],
            "same_second_bursts": out["together"]}


def run_tool(name: str, args: dict) -> dict:
    """Run one tool; the chat agent calls this same function through the client."""
    from logpulse.agents import chat
    if name not in _BY_NAME:
        raise KeyError(name)
    props = _BY_NAME[name]["inputSchema"]["properties"]
    unknown = set(args) - set(props)
    if unknown:
        raise ToolError(f"unknown argument(s) {sorted(unknown)}; allowed: {sorted(props)}")
    for k in _BY_NAME[name]["inputSchema"]["required"]:
        if not str(args.get(k, "")).strip():
            raise ToolError(f"missing required argument {k!r}")
    ds = args.get("dataset", "")
    if "dataset" in props and ds and ds not in SYSTEMS:
        raise ToolError(f"unknown dataset {ds!r}; use one of {SYSTEMS}")
    aid = str(args.get("anomaly_id", "")).strip()
    if aid:
        _anomaly_ok(ds, aid)
    if name == "risk_overview":
        return chat.risk_overview()
    if name == "profile":
        return chat.system_profile(ds)
    if name == "detect":
        return chat.top_incidents(ds, limit=max(1, min(50, int(args.get("limit", 5)))))
    if name == "get_evidence":
        return _get_evidence(ds, str(args["id"]).strip())
    if name == "explain":
        return chat.explain_anomaly(ds, aid)
    if name == "causal_graph":
        return _causal_graph(ds, aid)
    if name == "predict":
        if ds == "hdfs":
            return {"system": ds, "available": False, "reason": "HDFS is split into sessions, not time: no time-based risk"}
        from logpulse.detect.predict import risk_now
        return {"system": ds, **risk_now(ds)}
    if name == "search_runbooks":
        return chat.find_runbook(ds, str(args["query"]))
    if name == "investigate_incident":
        before = chat.USE_LLM_FOR_TEAM["on"]
        chat.USE_LLM_FOR_TEAM["on"] = bool(args.get("use_llm", False))
        try:
            return chat.investigate_incident(ds, aid)
        finally:
            chat.USE_LLM_FOR_TEAM["on"] = before
    raise KeyError(name)


def _masked(obj) -> dict:
    from logpulse.agents.tools import mask_for_llm
    return json.loads(mask_for_llm(json.dumps(obj, default=str)))


def handle(msg: dict) -> dict | None:
    """One JSON-RPC message in, one response out (None for notifications)."""
    mid, method, params = msg.get("id"), msg.get("method"), msg.get("params") or {}
    if mid is None:                                   # notification (e.g. notifications/initialized): no reply
        return None

    def ok(result):
        return {"jsonrpc": "2.0", "id": mid, "result": result}

    def err(code, text):
        return {"jsonrpc": "2.0", "id": mid, "error": {"code": code, "message": text}}

    if msg.get("jsonrpc") != "2.0" or not isinstance(method, str):
        return err(-32600, "invalid request")
    if method == "initialize":
        asked = params.get("protocolVersion")
        return ok({"protocolVersion": asked if asked in PROTOCOLS else PROTOCOLS[0],
                   "capabilities": {"tools": {"listChanged": False}}, "serverInfo": SERVER, "instructions": INSTRUCTIONS})
    if method == "ping":
        return ok({})
    if method == "tools/list":
        return ok({"tools": TOOLS})
    if method == "tools/call":
        name = params.get("name")
        if name not in _BY_NAME:
            return err(-32602, f"unknown tool {name!r}")
        try:
            out = _masked(run_tool(name, params.get("arguments") or {}))
            return ok({"content": [{"type": "text", "text": json.dumps(out, ensure_ascii=False)}],
                       "structuredContent": out, "isError": False})
        except ToolError as e:
            return ok({"content": [{"type": "text", "text": str(e)}], "isError": True})
        except Exception as e:                          # a tool bug: report it, keep the server alive
            traceback.print_exc(file=sys.stderr)
            return ok({"content": [{"type": "text", "text": f"{name} failed: {str(e)[:200]}"}], "isError": True})
    return err(-32601, f"method not found: {method}")


def main() -> None:
    out = sys.stdout
    sys.stdout = sys.stderr                             # anything a library prints must not corrupt the protocol
    sys.stdin.reconfigure(encoding="utf-8")
    out.reconfigure(encoding="utf-8", newline="\n")
    for line in sys.stdin:
        line = line.strip()
        if not line:
            continue
        try:
            msg = json.loads(line)
        except json.JSONDecodeError:
            reply = {"jsonrpc": "2.0", "id": None, "error": {"code": -32700, "message": "parse error"}}
        else:
            reply = [r for r in map(handle, msg) if r] if isinstance(msg, list) else handle(msg)
        if reply:
            out.write(json.dumps(reply, ensure_ascii=False, default=str) + "\n")
            out.flush()


if __name__ == "__main__":
    main()
