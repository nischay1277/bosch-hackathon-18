"""Investigation loop of the Log Analysis agent.

Instead of a fixed "take the top 5", the agent looks at the candidate anomalies, CHOOSES which to open, calls
tools to compare each with the training baseline / read its log lines / read its SHAP + counterfactual, and
proposes a verdict per anomaly: confirm, downgrade (looks benign) or escalate. It stops when it is satisfied or
the tool budget is spent. Tools compute every number; the agent only chooses and words. The Critic re-checks each
proposal against the same tools, and the gate checks every number in the text.

LLM path: tool calling (any LangChain chat model, e.g. Ollama llama3.2). Rules path (no LLM, or the LLM fails):
the same tools and the same decision rules, so the run always finishes.
"""
from __future__ import annotations

import json
import pickle
from functools import lru_cache

import pandas as pd
from pydantic import BaseModel, Field

from logpulse.agents import analysis_tools as T
from logpulse.common import config

MAX_TOOL_CALLS = 14
MAX_SECONDS = 180          # wall-clock budget for the LLM loop; after it the rules path finishes the job
MAX_ANOMALIES = 5
SEV = ["Low", "Medium", "High"]


# ---------------- tools (compute) ----------------
@lru_cache(maxsize=8)
def _ctx(dataset: str):
    out, art = config.processed_dir(dataset), config.artifacts_dir(dataset)
    units = pd.read_parquet(out / "units.parquet")
    counts = pd.read_parquet(out / "counts.parquet")
    tpl = pd.read_parquet(out / "templates.parquet").set_index("template_id")
    tr = units["split"].eq("train").to_numpy()
    share = counts.loc[tr].drop(columns="unit_id").sum() / max(units.loc[tr, "n_lines"].sum(), 1)
    with open(art / "detectors.pkl", "rb") as f:
        fitted = pickle.load(f)
    an = pd.read_parquet(out / "anomalies.parquet")
    return units, counts, tpl, share, fitted, an


def clear_cache():
    _ctx.cache_clear()


def _row(dataset: str, anomaly_id: str):
    units, counts, tpl, share, fitted, an = _ctx(dataset)
    a = an[an["anomaly_id"] == anomaly_id]
    if a.empty:
        raise KeyError(f"unknown anomaly_id {anomaly_id}")
    a = a.iloc[0]
    i = units.index[units["unit_id"] == a["unit_id"]][0]
    return a, i


def _name(tpl, col: str) -> tuple[str, str]:
    tid = int(col[1:])
    if tid in tpl.index:
        return str(tpl.at[tid, "name"] or tpl.at[tid, "text"])[:60], str(tpl.at[tid, "category"])
    return col, "other"


def list_candidates(dataset: str, limit: int = 12) -> list[dict]:
    """Highest-severity anomalies after training, with their dominant event type (so similar ones can be skipped)."""
    units, counts, tpl, share, fitted, _ = _ctx(dataset)
    top = T.top_anomalies(dataset, limit)
    out = []
    for _, a in top.iterrows():
        i = units.index[units["unit_id"] == a["unit_id"]][0]
        row = counts.iloc[i].drop("unit_id")
        exp = share.reindex(row.index).fillna(0) * float(units.at[i, "n_lines"])
        dom = (row / (exp + 1)).idxmax()
        out.append({"anomaly_id": a["anomaly_id"], "severity": a["severity"], "start": str(a["start"]),
                    "detectors": list(a["detectors"]), "dominant_event": _name(tpl, dom)[0]})
    return out


def _train_error_share(dataset: str) -> float:
    units = _ctx(dataset)[0]
    tr = units["split"].eq("train")
    return float(units.loc[tr, "n_error"].sum() / max(units.loc[tr, "n_lines"].sum(), 1))


def errors_unusual(cmp: dict) -> bool:
    """Are the error lines above their usual level? Without a baseline (live demo) any error line counts."""
    if "expected_error_lines" not in cmp:
        return cmp["error_lines"] > 0
    return cmp["error_lines"] > 3 * (cmp["expected_error_lines"] + 1) or cmp.get("z_error", 0) > cmp.get("spike_limit", 99)


def compare_to_baseline(dataset: str, anomaly_id: str) -> dict:
    """The unit vs the training baseline: volume, errors, new event types, event types far above/below expected."""
    units, counts, tpl, share, fitted, _ = _ctx(dataset)
    a, i = _row(dataset, anomaly_id)
    u = units.loc[i]
    row = counts.iloc[i].drop("unit_id")
    n = float(u["n_lines"])
    exp = share.reindex(row.index).fillna(0) * n
    above, below = [], []
    for c in row.index:
        cnt, e = float(row[c]), float(exp[c])
        name, cat = _name(tpl, c)
        if cnt >= 5 and cnt >= 3 * (e + 1):
            above.append({"event": name, "category": cat, "count": int(cnt), "expected": round(e, 1)})
        elif e >= 3 and cnt <= e / 3:
            below.append({"event": name, "category": cat, "count": int(cnt), "expected": round(e, 1)})
    above.sort(key=lambda d: d["count"] / (d["expected"] + 1), reverse=True)
    below.sort(key=lambda d: d["expected"], reverse=True)
    res = {"anomaly_id": anomaly_id, "severity": a["severity"], "detectors": list(a["detectors"]),
           "lines": int(n), "error_lines": int(u["n_error"]),
           "expected_error_lines": round(_train_error_share(dataset) * n, 1),   # errors at the usual training level
           "new_event_types": int(u["n_new_templates"]),
           "above_expected": above[:3], "below_expected": below[:3]}
    if "D3" in fitted:
        z = fitted["D3"].z(pd.DataFrame({"n_error": [u["n_error"]], "n_lines": [n]})).iloc[0]
        res.update({"z_error": round(float(z["z_error"]), 1), "z_lines": round(float(z["z_lines"]), 1),
                    "spike_limit": round(float(fitted["D3"].threshold), 1)})
    return res


def get_log_lines(dataset: str, anomaly_id: str) -> dict:
    a, _ = _row(dataset, anomaly_id)
    ev = pd.read_parquet(config.processed_dir(dataset) / "evidence.parquet")
    ev = ev[ev["evidence_id"].isin(list(a["evidence_ids"])) & ev["kind"].eq("log_lines")]
    if ev.empty:
        return {"anomaly_id": anomaly_id, "lines": "not collected (only the top 30 anomalies keep raw lines)"}
    return {"anomaly_id": anomaly_id, "ref": ev.iloc[0]["ref"], "lines": ev.iloc[0]["summary"][:700]}


def get_explanation(dataset: str, anomaly_id: str) -> dict:
    ex = json.loads((config.processed_dir(dataset) / "explanations.json").read_text()).get(anomaly_id)
    if not ex:
        return {"anomaly_id": anomaly_id, "explanation": "none (SHAP is computed for D5/LightGBM flags in the top 30)"}
    _, _, tpl, _, _, _ = _ctx(dataset)

    def nice(f):
        return f"{f} ({_name(tpl, f[2:])[0]})" if f[:2] in ("p_", "c_") else f
    return {"anomaly_id": anomaly_id, "detector": ex["detector"],
            "shap_top": [{"feature": nice(s["feature"]), "value": s["value"]} for s in ex["shap"][:3]],
            "counterfactual": {**ex["counterfactual"], "feature": nice(ex["counterfactual"]["feature"])}}


# ---------------- decision rules (shared by the rules path and the Critic) ----------------
def rule_verdict(cmp: dict) -> tuple[str, str]:
    if not errors_unusual(cmp) and cmp["new_event_types"] == 0 and len(cmp["above_expected"]) == 1 \
            and not cmp["below_expected"]:
        e = cmp["above_expected"][0]
        return "downgrade", (f"benign repetition: only '{e['event']}' is high ({e['count']} vs {e['expected']} "
                             f"expected), no error lines, no new event types")
    if cmp["severity"] == "High":
        pass                                   # already High: escalating changes nothing, so confirm with the facts
    elif cmp.get("z_error", 0) > cmp.get("spike_limit", 99) and cmp["error_lines"] >= 10:
        return "escalate", f"error spike: {cmp['error_lines']} error lines (z={cmp['z_error']})"
    elif cmp["new_event_types"] > 0 and any(e["category"] == "error" for e in cmp["above_expected"]):
        return "escalate", f"{cmp['new_event_types']} new event types together with error events above expected"
    parts = [f"{cmp['error_lines']} error lines", f"{cmp['new_event_types']} new event types"]
    if cmp["above_expected"]:
        e = cmp["above_expected"][0]
        parts.append(f"'{e['event']}' {e['count']} vs {e['expected']} expected")
    if cmp["below_expected"]:
        e = cmp["below_expected"][0]
        parts.append(f"'{e['event']}' only {e['count']} vs {e['expected']} expected")
    return "confirm", "; ".join(parts)


def check_proposal(cmp: dict, verdict: str) -> tuple[bool, str]:
    """Critic: is the proposed verdict supported by the tool facts?"""
    if verdict == "downgrade" and (errors_unusual(cmp) or cmp["new_event_types"] > 0):
        exp = f" (about {cmp['expected_error_lines']} expected)" if "expected_error_lines" in cmp else ""
        return False, (f"cannot downgrade: {cmp['error_lines']} error lines{exp}, "
                       f"{cmp['new_event_types']} new event types")
    if verdict == "escalate" and cmp["error_lines"] == 0 and cmp["new_event_types"] == 0 and not cmp["below_expected"]:
        return False, "cannot escalate: no error lines, no new event types, nothing missing"
    return True, "supported by the baseline comparison"


# Measured 2026-12-08 (logpulse/eval/agent_eval.py, BGL, 60 flagged test windows, llama3.2 and qwen2.5:7b):
# letting the agent lower severity removed 2 of 15 real anomalies to drop 1 of 45 false alarms.
# So an agent may never silence an alert on its own: a downgrade goes to the human review queue.
AUTO_DOWNGRADE = False


def apply_verdict(old: str | None, verdict: str, accepted: bool) -> tuple[str | None, bool]:
    """Severity after triage, and whether a human must review it."""
    if not old or not accepted:
        return old, False
    if verdict == "downgrade" and not AUTO_DOWNGRADE:
        return old, True
    return new_severity(old, verdict), False


def new_severity(old: str, verdict: str) -> str:
    k = SEV.index(old)
    return SEV[max(0, k - 1)] if verdict == "downgrade" else SEV[min(2, k + 1)] if verdict == "escalate" else old


# ---------------- rules path ----------------
def investigate_rules(dataset: str, skip: set[str] = frozenset()) -> dict:
    steps, proposals, facts, seen_patterns = [], [], {}, {}
    cands = list_candidates(dataset)
    steps.append({"tool": "list_candidates", "args": {}, "result": f"{len(cands)} candidates"})
    for c in cands:
        if len(proposals) >= MAX_ANOMALIES or len(steps) >= MAX_TOOL_CALLS:
            break
        if c["anomaly_id"] in skip:
            continue
        key = (c["dominant_event"], tuple(c["detectors"]))
        if key in seen_patterns:          # same pattern as one already investigated: do not spend a tool call
            steps.append({"tool": "skip", "args": {"anomaly_id": c["anomaly_id"]},
                          "result": f"same pattern as {seen_patterns[key]}"})
            continue
        seen_patterns[key] = c["anomaly_id"]
        cmp = compare_to_baseline(dataset, c["anomaly_id"])
        facts[c["anomaly_id"]] = cmp
        steps.append({"tool": "compare_to_baseline", "args": {"anomaly_id": c["anomaly_id"]}, "result": _short(cmp)})
        verdict, reason = rule_verdict(cmp)
        if verdict != "confirm" and len(steps) < MAX_TOOL_CALLS:      # look closer before changing a severity
            ex = get_explanation(dataset, c["anomaly_id"])
            facts[c["anomaly_id"] + ":explanation"] = ex
            steps.append({"tool": "get_explanation", "args": {"anomaly_id": c["anomaly_id"]}, "result": _short(ex)})
        proposals.append({"anomaly_id": c["anomaly_id"], "verdict": verdict, "reason": reason, "by": "rules",
                          "old_severity": cmp["severity"]})
    return {"by": "rules", "steps": steps, "proposals": proposals, "tool_facts": facts}


def _short(d) -> str:
    return json.dumps(d, default=str)[:300]


# ---------------- LLM path (tool calling) ----------------
class Verdict(BaseModel):
    anomaly_id: str
    verdict: str = Field(description="confirm, downgrade or escalate")
    reason: str


class Verdicts(BaseModel):
    verdicts: list[Verdict]


def investigate_llm(dataset: str, llm, skip: set[str] = frozenset(), feedback: list[str] | None = None) -> dict:
    from langchain_core.messages import HumanMessage, SystemMessage, ToolMessage
    from langchain_core.tools import StructuredTool

    from logpulse.agents.tools import mask_for_llm
    steps, proposals, facts = [], [], {}
    done = {"finished": False}

    def t_compare(anomaly_id: str) -> str:
        """Compare one anomaly with the training baseline: lines, error lines, new event types, z-scores, and the
        event types far above or below their expected count."""
        r = compare_to_baseline(dataset, anomaly_id)
        facts[anomaly_id] = r
        return json.dumps(r)

    def t_lines(anomaly_id: str) -> str:
        """Read up to 5 raw log lines of one anomaly (errors and new event types first)."""
        return mask_for_llm(json.dumps(get_log_lines(dataset, anomaly_id)))

    def t_explain(anomaly_id: str) -> str:
        """Read the SHAP top features and the counterfactual of one anomaly (if a model flagged it)."""
        r = get_explanation(dataset, anomaly_id)
        facts[anomaly_id + ":explanation"] = r
        return json.dumps(r)

    def t_propose(anomaly_id: str, verdict: str, reason: str) -> str:
        """Record your verdict for one anomaly you have compared with the baseline. verdict is one of: confirm,
        downgrade (looks benign), escalate (worse than its severity). reason: one sentence citing tool results."""
        verdict = verdict.strip().lower()
        if verdict not in ("confirm", "downgrade", "escalate"):
            return "verdict must be confirm, downgrade or escalate"
        if anomaly_id not in facts:
            return "call compare_to_baseline for this anomaly first"
        if any(p["anomaly_id"] == anomaly_id for p in proposals):
            return "already proposed"
        proposals.append({"anomaly_id": anomaly_id, "verdict": verdict, "reason": reason.strip()[:300], "by": "llm",
                          "old_severity": facts[anomaly_id]["severity"]})
        return f"recorded ({len(proposals)} of at most {MAX_ANOMALIES})"

    def t_finish(summary: str) -> str:
        """Stop investigating. summary: one sentence about what you found."""
        done["finished"] = True
        return "ok"

    tools = [StructuredTool.from_function(f, name=n) for f, n in
             [(t_compare, "compare_to_baseline"), (t_lines, "get_log_lines"), (t_explain, "get_explanation"),
              (t_propose, "propose"), (t_finish, "finish")]]
    by_name = {t.name: t for t in tools}
    cands = [c for c in list_candidates(dataset) if c["anomaly_id"] not in skip][:8]
    steps.append({"tool": "list_candidates", "args": {}, "result": f"{len(cands)} candidates"})
    msgs = [SystemMessage(
        "You are the Log Analysis agent of a log monitoring system. Investigate the candidate anomalies. "
        f"Pick at most {MAX_ANOMALIES}, High first, and skip ones whose dominant_event and detectors repeat an "
        "anomaly you already checked. For each: call compare_to_baseline, optionally get_explanation or "
        "get_log_lines, then call propose with confirm / downgrade / escalate. Downgrade when nothing is broken "
        "(no error lines, no new event types, only one event type repeating). Escalate when errors spike. "
        "Never invent numbers: only repeat numbers from tool results. Call finish when done."),
        HumanMessage(f"Dataset: {dataset}. Candidates:\n" + mask_for_llm(json.dumps(cands, default=str))
                     + ("\nCritic feedback from the last round: " + "; ".join(feedback) if feedback else ""))]
    import time
    model = llm.bind_tools(tools)
    calls, deadline = 0, time.monotonic() + MAX_SECONDS
    nudged = False
    while calls < MAX_TOOL_CALLS and not done["finished"] and len(proposals) < MAX_ANOMALIES             and time.monotonic() < deadline:
        resp = model.invoke(msgs)
        msgs.append(resp)
        if not resp.tool_calls:
            open_ids = [k for k in facts if ":" not in k and not any(p["anomaly_id"] == k for p in proposals)]
            if open_ids and not nudged:          # one reminder, small models often stop before proposing
                nudged = True
                msgs.append(HumanMessage(f"Now call propose for each anomaly you compared: {open_ids}."))
                continue
            break
        for tc in resp.tool_calls:
            calls += 1
            tool = by_name.get(tc["name"])
            try:
                out = tool.invoke(tc["args"]) if tool else f"unknown tool {tc['name']}"
            except Exception as e:
                out = f"error: {str(e)[:150]}"
            steps.append({"tool": tc["name"], "args": tc["args"], "result": str(out)[:300]})
            msgs.append(ToolMessage(content=str(out)[:900], tool_call_id=tc["id"]))
    # anomalies it opened but gave no verdict for: one structured call over the tool results it collected
    open_ids = [k for k in facts if ":" not in k and not any(p["anomaly_id"] == k for p in proposals)][:MAX_ANOMALIES]
    if open_ids and len(proposals) < MAX_ANOMALIES and time.monotonic() < deadline:
        try:
            out = llm.with_structured_output(Verdicts).invoke(
                "For each anomaly give a verdict: confirm, downgrade (nothing broken: no error lines, no new event "
                "types, only one event type repeating) or escalate (errors spike). Reason: one sentence using only "
                "numbers from the data.\n" + mask_for_llm(json.dumps({k: facts[k] for k in open_ids})[:6000]))
            steps.append({"tool": "verdicts", "args": {"anomaly_ids": open_ids},
                          "result": json.dumps([v.model_dump() for v in out.verdicts])[:300]})
            for v in out.verdicts:
                if v.anomaly_id in open_ids and len(proposals) < MAX_ANOMALIES:
                    t_propose(v.anomaly_id, v.verdict, v.reason)
        except Exception as e:
            steps.append({"tool": "verdicts", "args": {}, "result": f"error: {str(e)[:150]}"})
    return {"by": "llm", "steps": steps, "proposals": proposals, "tool_facts": facts}


def investigate(dataset: str, skip: set[str] = frozenset(), feedback: list[str] | None = None) -> dict:
    from logpulse.agents.llm import get_llm
    clear_cache()
    llm = get_llm()
    if llm is not None:
        try:
            res = investigate_llm(dataset, llm, skip, feedback)
            if res["proposals"]:
                return res
            fallback = "the LLM made no valid proposal"
        except Exception as e:
            fallback = f"LLM failed: {str(e)[:120]}"
        res = investigate_rules(dataset, skip)
        res["fallback_reason"] = fallback
        return res
    return investigate_rules(dataset, skip)
