"""Orchestrator agent: plans which datasets to run, in what order, and how lines are grouped.

LLM path (with a key): the LLM proposes a plan; code validates it (same datasets, allowed unit types);
up to 2 replans. No key, or no valid plan -> the default plan.
"""
from __future__ import annotations

from typing import Literal

from pydantic import BaseModel

from logpulse.agents.llm import get_llm
from logpulse.common import config

DEFAULT_ORDER = ["openssh", "bgl", "healthapp", "proxifier", "hdfs", "windows"]   # small -> large, labels early
STEPS = ["parser_agent", "ingest", "log_analysis", "critic", "gate"]
MAX_REPLANS = 2


class PlanSpec(BaseModel):
    datasets: list[str]
    unit_type: dict[str, Literal["session", "window"]]
    reason: str


def default_plan(requested: list[str] | None = None) -> dict:
    wanted = [d for d in DEFAULT_ORDER if not requested or d in requested]
    return {"datasets": wanted, "unit_type": {d: ("session" if d == "hdfs" else "window") for d in wanted},
            "steps": STEPS, "made_by": "default", "reason": "small files first to build the pipeline; labelled sets early"}


def check_plan(plan: dict, requested: list[str]) -> list[str]:
    problems = []
    if sorted(plan["datasets"]) != sorted(requested):
        problems.append("plan must contain exactly the requested datasets")
    for d in plan["datasets"]:
        if d not in config.DATASETS:
            problems.append(f"unknown dataset {d}")
        if plan["unit_type"].get(d) == "session" and d != "hdfs":
            problems.append(f"{d} has no session id; use window")
    return problems


def make_plan(requested: list[str] | None = None, log=print, ask_llm: bool = False) -> dict:
    """The batch pipeline is a fixed procedure (every dataset, a known unit type), so by default code makes the plan:
    an LLM here only reordered a list and was overruled by the checks. Agent decisions are kept for steps whose next
    move depends on what was just found (investigation, linking, advice). ask_llm=True keeps the old LLM path."""
    base = default_plan(requested)
    if not ask_llm:
        log(f"orchestrator: fixed pipeline plan (code) {base['datasets']}")
        return {**base, "made_by": "code", "reason": "fixed procedure: every dataset, its known unit type"}
    llm = get_llm()
    if llm is None:
        log(f"orchestrator: no LLM key -> default plan {base['datasets']}")
        return base
    feedback = ""
    for attempt in range(1 + MAX_REPLANS):
        try:
            spec = llm.with_structured_output(PlanSpec).invoke(
                f"Plan a log-analysis run over these datasets: {base['datasets']}. HDFS has block sessions; "
                f"the others are grouped by time window. Order them and say why. {feedback}")
            plan = {"datasets": spec.datasets, "unit_type": spec.unit_type, "steps": STEPS,
                    "made_by": "llm", "reason": spec.reason}
            problems = check_plan(plan, base["datasets"])
            if not problems:
                log(f"orchestrator: LLM plan accepted {plan['datasets']}")
                return plan
            feedback = "Previous plan was rejected: " + "; ".join(problems)
        except Exception as e:
            feedback = f"Previous attempt failed: {str(e)[:120]}"
    log("orchestrator: LLM plan rejected -> default plan")
    return base
