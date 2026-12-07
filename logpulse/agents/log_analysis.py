"""Log Analysis agent -> Critic -> Code gate (Milestone 2 part of the LangGraph run).

Log Analysis decides WHICH detectors to run (LLM if configured, else the default set; D1-D3 can never be cut),
calls the detection/evaluation tools, collects the top anomalies with evidence, and drafts a short summary.
The Critic checks the draft (evidence present, detectors that flag too much, ungrounded numbers) and can send it
back once (at most 2 rounds). The gate checks every number against the facts, then writes findings.json.
"""
from __future__ import annotations

import json

import pandas as pd
from pydantic import BaseModel, Field

from logpulse.agents import analysis_tools as T
from logpulse.agents.investigator import apply_verdict, check_proposal, investigate, rule_verdict
from logpulse.agents.llm import get_llm, model_name
from logpulse.agents.tools import mask_for_llm, trace
from logpulse.agents.validator import check_claims, check_numbers
from logpulse.common import config
from logpulse.common.schema import Findings
from logpulse.detect.detectors import NEVER_CUT
from logpulse.detect.run import default_detectors, run_detection
from logpulse.eval.evaluator import evaluate

MAX_ROUNDS = 2
DRIFT_RATE = 0.20      # a detector flagging more than 20% of the units after training is treated as drift
TOP_K = 5


class DetectorChoice(BaseModel):
    detectors: list[str] = Field(description="detector names to run, from the allowed list")
    reason: str


def choose_detectors(dataset: str, drop: list[str], ask_llm: bool = False) -> tuple[list[str], str, str]:
    allowed = [d for d in default_detectors(dataset) if d not in drop]
    # Which detectors run is a fixed rule (D1-D3 + D5 always, LightGBM on labelled data, minus what the Critic
    # dropped for drift). An LLM choice here was always overruled by the plan check, so code decides.
    llm = get_llm() if ask_llm else None
    if llm is not None:
        try:
            prof = T.load_profile(dataset)
            ask = (f"Dataset {dataset}: {json.dumps({k: prof.get(k) for k in ('events', 'unit_type', 'window', 'labelled')})}. "
                   f"Allowed detectors: {allowed}. D1, D2, D3 must always run. Pick the detectors to run.")
            choice = llm.with_structured_output(DetectorChoice).invoke(mask_for_llm(ask))
            picked = [d for d in choice.detectors if d in allowed]
            # plan check: D1-D3 always, D5 always (unless the Critic dropped it), LightGBM always on labelled data
            must = set(NEVER_CUT) | {"D5"} | ({"LGBM"} if config.DATASETS[dataset].labelled else set())
            added = sorted((must & set(allowed)) - set(picked))
            return (sorted(set(picked) | (must & set(allowed)), key=allowed.index), "llm",
                    choice.reason + (f" (plan check added {added})" if added else ""))
        except Exception as e:  # timeout / bad output -> rules
            return allowed, "rules", f"LLM failed ({str(e)[:80]}); default set"
    return allowed, "code", "fixed rule: D1-D3 always, D5 always, LightGBM only for labelled data" + (
        f"; dropped {drop} after the critic's review" if drop else "")


def outside_train_rates(dataset: str) -> dict:
    s = pd.read_parquet(config.processed_dir(dataset) / "detector_scores.parquet")
    s = s[s["split"] != "train"]
    return {c[:-5]: round(float(s[c].mean()), 4) for c in s.columns if c.endswith("_flag")}


def build_facts(dataset: str, det: dict, ev: dict) -> dict:
    prof = T.load_profile(dataset)
    top = T.top_anomalies(dataset, TOP_K)
    reports = [T.anomaly_report(dataset, r).model_dump(mode="json") for _, r in top.iterrows()]
    return {"dataset": dataset,
            "profile": {k: prof.get(k) for k in ("events", "time_from", "time_to", "time_span", "components", "unit_type", "window",
                                                  "templates_learned", "templates_new_after_freeze", "label_ratio_lines",
                                                  "header_split_pct", "units_per_split", "anomaly_ratio_by_split", "year_assumed",
                                                  "archive_truncated", "sliced_at_line") if k in prof},
            "detection": det, "flag_rate_after_training": outside_train_rates(dataset), "evaluation": ev,
            "top_anomalies": reports, "early_signals": T.early_signals(dataset),
            "affected_components": T.affected_components(dataset, top)}


def rules_summary(f: dict) -> str:
    p, d, ev = f["profile"], f["detection"], f["evaluation"]
    sev = d.get("by_severity", {})
    parts = [f"{f['dataset']}: {p.get('events')} events in {p.get('unit_type')}s; detectors {', '.join(d['detectors'])} "
             f"found {d['anomalies']} anomalies (High {sev.get('High', 0)}, Medium {sev.get('Medium', 0)}, Low {sev.get('Low', 0)})."]
    if f["top_anomalies"]:
        a = f["top_anomalies"][0]["anomaly"]
        parts.append(f"Top anomaly {a['anomaly_id']} at {a['start']} ({a['severity']}): {a['reason']}.")
    if ev.get("kind") == "labelled":
        e = ev["ensemble_any"]
        parts.append(f"Test split: precision {e['precision']}, recall {e['recall']}, F1 {e['f1']}, MCC {e['mcc']}.")
    elif ev:
        parts.append(f"SYNTHETIC injection test: mean detection rate {ev.get('mean_detection_rate')}, "
                     f"false-positive rate {ev.get('false_positive_rate')} on untouched test units.")
    if f["affected_components"]:
        c = f["affected_components"][0]
        parts.append(f"Most affected component: {c['component']} ({c['error_lines']} error lines in the top anomalies).")
    return " ".join(parts)


def draft_summary(facts: dict) -> tuple[str, str]:
    llm = get_llm()
    if llm is None:
        return rules_summary(facts), "rules"
    try:
        slim = {k: facts[k] for k in ("dataset", "profile", "detection", "evaluation", "early_signals", "affected_components")}
        slim["top_anomalies"] = [r["anomaly"] for r in facts["top_anomalies"]]
        msg = ("You are a site reliability analyst. Write 3-5 plain sentences summarising these log anomaly facts. "
               "Use ONLY numbers that appear in the facts, copied exactly. Say 'SYNTHETIC' for injected results. "
               "Never say 'causes' or 'proves'.\nFACTS:\n" + mask_for_llm(json.dumps(slim, default=str)[:12000]))
        return str(llm.invoke(msg).content).strip(), "llm"
    except Exception:
        return rules_summary(facts), "rules"


def _facts_path(dataset: str):
    return config.artifacts_dir(dataset) / "facts.json"


# ---------------- graph nodes ----------------
def log_analysis(state) -> dict:
    ds = state["current"]
    prev = state.get("analysis", {}).get(ds, {})
    rnd = prev.get("round", 0) + 1
    drop = state.get("critic", {}).get(ds, {}).get("drop_detectors", []) if rnd > 1 else []
    dets, decided_by, why = choose_detectors(ds, drop)
    trace(state["run_id"], "log_analysis", "decision", ds, round=rnd, detectors=dets, decided_by=decided_by, reason=why)
    det = run_detection(ds, dets)
    ev = evaluate(ds)
    facts = build_facts(ds, det, ev)
    # investigation loop: the agent chooses which anomalies to open and what to call next
    feedback = state.get("critic", {}).get(ds, {}).get("feedback", []) if rnd > 1 else []
    inv = investigate(ds, feedback=feedback)
    for st in inv["steps"]:
        trace(state["run_id"], "log_analysis", "tool_call", ds, round=rnd, by=inv["by"], **st)
    facts["investigation"] = inv
    chosen = [p["anomaly_id"] for p in inv["proposals"]]
    if chosen:                                 # report the anomalies the agent chose to investigate
        an = T.top_anomalies(ds, 50)
        an = an[an["anomaly_id"].isin(chosen)].set_index("anomaly_id").loc[chosen].reset_index()
        facts["top_anomalies"] = [T.anomaly_report(ds, r).model_dump(mode="json") for _, r in an.iterrows()]
    _facts_path(ds).write_text(json.dumps(facts, indent=2, default=str))
    draft, by = draft_summary(facts)
    return {"analysis": {**state.get("analysis", {}),
                         ds: {"round": rnd, "detectors": dets, "decided_by": decided_by, "reason": why,
                              "draft": draft, "generated_by": by, "anomalies": det["anomalies"],
                              "investigated_by": inv["by"], "proposals": len(inv["proposals"])}}}


def critic(state) -> dict:
    ds = state["current"]
    a = state["analysis"][ds]
    facts = json.loads(_facts_path(ds).read_text())
    issues, drop = [], []
    for r in facts["top_anomalies"]:
        if not any(e["kind"] == "log_lines" for e in r["evidence"]):
            issues.append(f"{r['anomaly']['anomaly_id']} has no raw log lines as evidence")
    for name, rate in facts["flag_rate_after_training"].items():
        if rate > DRIFT_RATE:
            if name in NEVER_CUT or name == "LGBM":
                issues.append(f"{name} flags {rate:.1%} of units after training: likely drift; keep it (never-cut) "
                              f"and report it as a caveat")
            else:
                issues.append(f"{name} flags {rate:.1%} of units after training: likely drift, drop it and re-run")
                drop.append(name)
    bad = check_numbers(a["draft"], facts)
    if bad:
        issues.append(f"numbers not found in the facts: {bad[:5]}")
    # re-check every proposal against the same tool facts
    inv = facts.get("investigation", {})
    checks, feedback = {}, []
    for prop in inv.get("proposals", []):
        ok, why = check_proposal(inv["tool_facts"][prop["anomaly_id"]], prop["verdict"])
        checks[prop["anomaly_id"]] = {"accepted": ok, "why": why}
        if not ok:
            issues.append(f"{prop['anomaly_id']} {prop['verdict']} rejected: {why}")
            feedback.append(f"{prop['anomaly_id']}: {prop['verdict']} rejected ({why})")
    revise = (bool(drop) or (bool(feedback) and inv.get("by") == "llm")) and a["round"] < MAX_ROUNDS
    verdict = "revise" if revise else "accept"
    trace(state["run_id"], "critic", "verdict", ds, verdict=verdict, issues=issues, round=a["round"])
    hist = state.get("critic", {}).get(ds, {}).get("history", []) if a["round"] > 1 else []
    hist = hist + [{"round": a["round"], "verdict": verdict, "issues": issues, "detectors": a["detectors"]}]
    return {"critic": {**state.get("critic", {}), ds: {"verdict": verdict, "issues": issues, "drop_detectors": drop,
                                                       "round": a["round"], "history": hist, "checks": checks,
                                                       "feedback": feedback}}}


def route_critic(state) -> str:
    c = state.get("critic", {}).get(state["current"], {})
    return "revise" if c.get("verdict") == "revise" else "accept"


def gate(state) -> dict:
    ds = state["current"]
    a, c = state["analysis"][ds], state.get("critic", {}).get(ds, {})
    facts = json.loads(_facts_path(ds).read_text())
    summary, by = a["draft"], a["generated_by"]
    bad = check_numbers(summary, facts)
    if bad:                                   # ungrounded numbers -> fall back to the rules text
        summary, by = rules_summary(facts), "rules"
    signals = [f"{s['template']} ({s['text'][:60]}) is {s['lift']}x more frequent {s['where']} High anomalies "
               f"({s['seen_in']} of {s['of']})" for s in facts["early_signals"]]
    comps = [f"{x['component']}: {x['error_lines']} error lines, {x['lines']} lines" for x in facts["affected_components"]]
    # apply the accepted proposals (triage); reasons with numbers that are not in the facts get the rules reason
    inv, checks, triage = facts.get("investigation", {}), c.get("checks", {}), []
    for prop in inv.get("proposals", []):
        aid = prop["anomaly_id"]
        ok = checks.get(aid, {}).get("accepted", False)
        reason, reason_by = prop["reason"], prop["by"]
        blocked = check_numbers(reason, facts) + check_claims(reason, inv["tool_facts"][aid])
        if blocked:                           # a number or a claim the facts don't support -> rules reason
            reason, reason_by = rule_verdict(inv["tool_facts"][aid])[1], "rules"
        final, review = apply_verdict(prop["old_severity"], prop["verdict"], ok)
        triage.append({"anomaly_id": aid, "verdict": prop["verdict"], "accepted": ok, "needs_human_review": review,
                       "critic": checks.get(aid, {}).get("why"), "old_severity": prop["old_severity"],
                       "final_severity": final, "reason": reason, "reason_by": reason_by,
                       "gate_blocked": blocked})
    if config.DATASETS[ds].labelled and triage:      # report only: labels are never shown to the agent
        an = pd.read_parquet(config.processed_dir(ds) / "anomalies.parquet", columns=["anomaly_id", "unit_id"])
        units = pd.read_parquet(config.processed_dir(ds) / "units.parquet", columns=["unit_id", "label"])
        lab = an.merge(units, on="unit_id").set_index("anomaly_id")["label"]
        for t in triage:
            t["true_label"] = None if pd.isna(lab.get(t["anomaly_id"])) else int(lab.get(t["anomaly_id"]))
            t["verdict_correct"] = None if t["true_label"] is None else (
                (t["true_label"] == 0) if t["verdict"] == "downgrade" else (t["true_label"] == 1))
    tri = {t["anomaly_id"]: t for t in triage}
    for r in facts["top_anomalies"]:
        t = tri.get(r["anomaly"]["anomaly_id"])
        if t and t["accepted"] and t["final_severity"] != t["old_severity"]:
            r["anomaly"]["severity"] = t["final_severity"]
            r["anomaly"]["reason"] += f" | triage: {t['verdict']} from {t['old_severity']}: {t['reason']}"
    findings = Findings(dataset_profile=facts["profile"], top_anomalies=facts["top_anomalies"], early_signals=signals,
                        affected_components=comps, evaluation=facts["evaluation"], generated_by=by)
    out = config.processed_dir(ds)
    (out / "findings.json").write_text(findings.model_dump_json(indent=2))
    caveats = [i for h in c.get("history", []) for i in h["issues"] if "drift" in i]
    analysis = {"dataset": ds, "summary": summary, "generated_by": by, "model": model_name() if by == "llm" else None,
                "rounds": a["round"], "detectors": a["detectors"], "detector_choice": a["reason"],
                "critic_issues": c.get("issues", []), "critic_history": c.get("history", []), "caveats": caveats,
                "investigation": {"by": inv.get("by"), "fallback_reason": inv.get("fallback_reason"),
                                  "steps": inv.get("steps", []), "triage": triage},
                "gate": {"ungrounded_numbers": bad,
                                                                                     "passed": not bad}}
    (out / "analysis.json").write_text(json.dumps(analysis, indent=2))
    return {"findings": {**state.get("findings", {}), ds: {"summary": summary, "anomalies": a["anomalies"],
                                                           "rounds": a["round"], "gate_passed": not bad}}}


def add_analysis_nodes(g, after: str, safe) -> str:
    g.add_node("log_analysis", safe("log_analysis")(log_analysis))
    g.add_node("critic", safe("critic")(critic))
    g.add_node("gate", safe("gate")(gate))
    g.add_edge(after, "log_analysis")
    g.add_edge("log_analysis", "critic")
    g.add_conditional_edges("critic", route_critic, {"revise": "log_analysis", "accept": "gate"})
    return "gate"
