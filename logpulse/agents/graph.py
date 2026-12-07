"""LangGraph run: Orchestrator -> per dataset [Parser agent -> ingest tools -> Log Analysis -> Critic -> gate].

State is checkpointed in SQLite (runs/checkpoints.sqlite): rerunning with the same thread id resumes
from the last finished node. Every node has a rules fallback, so the run works with no LLM key.
"""
from __future__ import annotations

import sqlite3
from datetime import datetime
from typing import TypedDict

from langgraph.checkpoint.sqlite import SqliteSaver
from langgraph.graph import END, START, StateGraph

from logpulse.agents.orchestrator import make_plan
from logpulse.agents.parser_agent import adapter_from_layout, run_parser_agent
from logpulse.agents.tools import trace
from logpulse.common import config


class RunState(TypedDict, total=False):
    run_id: str
    requested: list[str]
    plan: dict
    queue: list[str]
    current: str
    layouts: dict
    ingest: dict
    analysis: dict
    critic: dict
    findings: dict
    errors: list


def _plain(obj):
    """State is checkpointed with msgpack: turn numpy scalars/arrays and timestamps into plain Python."""
    import json
    return json.loads(json.dumps(obj, default=lambda o: o.item() if hasattr(o, "item") else
                                 o.tolist() if hasattr(o, "tolist") else str(o)))


def _safe(node: str):
    """Wrap a node: log to the trace, and on an exception record it and keep the run going."""
    def deco(fn):
        def run(state: RunState) -> dict:
            ds = state.get("current")
            trace(state["run_id"], node, "start", ds)
            try:
                update = _plain(fn(state))
                trace(state["run_id"], node, "end", ds, keys=sorted(update))
                return update
            except Exception as e:  # fallback: record and continue with the next step
                trace(state["run_id"], node, "error", ds, error=str(e)[:300])
                return {"errors": state.get("errors", []) + [{"node": node, "dataset": ds, "error": str(e)[:300]}]}
        run.__name__ = node
        return run
    return deco


@_safe("orchestrator")
def orchestrator(state: RunState) -> dict:
    plan = make_plan(state.get("requested"))
    trace(state["run_id"], "orchestrator", "plan", None, plan=plan)
    return {"plan": plan, "queue": list(plan["datasets"]), "layouts": {}, "ingest": {}, "findings": {}, "errors": []}


def next_dataset(state: RunState) -> dict:
    queue = list(state.get("queue", []))
    return {"current": queue[0], "queue": queue[1:]}


@_safe("parser_agent")
def parser_agent(state: RunState) -> dict:
    ds = state["current"]
    layout = run_parser_agent(ds)
    return {"layouts": {**state.get("layouts", {}), ds: {k: layout[k] for k in ("decided_by", "parse_quality", "metrics")
                                                          if k in layout}}}


@_safe("ingest")
def ingest(state: RunState) -> dict:
    from logpulse.detect.features import build_units
    from logpulse.ingest.profile import build_profile
    from logpulse.ingest.store import parse_dataset
    import json
    ds = state["current"]
    layout = json.loads((config.artifacts_dir(ds) / "layout.json").read_text())
    stats = parse_dataset(ds, adapter=adapter_from_layout(ds, layout), layout_source=layout["decided_by"])
    build_units(ds)
    prof = build_profile(ds)
    from logpulse.ingest.naming import name_templates
    name_templates(ds)           # LLM names for the top event types (cached), rules names for the rest
    summary = {"events": prof["events"], "templates": prof["templates_learned"] + prof["templates_new_after_freeze"],
               "header_split_pct": stats["header_split_pct"], "unit_type": prof["unit_type"], "window": prof["window"]}
    return {"ingest": {**state.get("ingest", {}), ds: summary}}


def route_after_dataset(state: RunState) -> str:
    return "next" if state.get("queue") else "end"


def build_graph(checkpointer=None):
    g = StateGraph(RunState)
    g.add_node("orchestrator", orchestrator)
    g.add_node("next_dataset", next_dataset)
    g.add_node("parser_agent", parser_agent)
    g.add_node("ingest", ingest)
    g.add_edge(START, "orchestrator")
    g.add_edge("orchestrator", "next_dataset")
    g.add_edge("next_dataset", "parser_agent")
    g.add_edge("parser_agent", "ingest")
    last = "ingest"
    try:  # Milestone 2 nodes, added when their modules exist
        from logpulse.agents.log_analysis import add_analysis_nodes
        last = add_analysis_nodes(g, after="ingest", safe=_safe)
    except ImportError:
        pass
    g.add_conditional_edges(last, route_after_dataset, {"next": "next_dataset", "end": END})
    return g.compile(checkpointer=checkpointer)


def run(datasets: list[str] | None = None, thread_id: str | None = None) -> dict:
    config.RUNS_DIR.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(config.RUNS_DIR / "checkpoints.sqlite", check_same_thread=False)
    graph = build_graph(SqliteSaver(conn))
    thread_id = thread_id or datetime.now().strftime("run-%Y%m%d-%H%M%S")
    cfg = {"configurable": {"thread_id": thread_id}, "recursion_limit": 200}
    snapshot = graph.get_state(cfg)
    if snapshot.next:   # unfinished run with this id -> resume from the last finished node
        print(f"resuming {thread_id} at {snapshot.next}")
        result = graph.invoke(None, cfg)
    else:
        result = graph.invoke({"run_id": thread_id, "requested": datasets or []}, cfg)
    conn.close()
    print(f"run {thread_id} finished; trace: {config.RUNS_DIR / (thread_id + '.jsonl')}")
    return result
