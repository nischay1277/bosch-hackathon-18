"""Live demo: push a handful of raw log lines (e.g. 10) through the same agents and frozen models, step by step.

Orchestrator agent  -> which system do these lines come from? (tries every saved layout; LLM picks, code checks)
Parser agent        -> split each header with the saved layout.json
Drain3 tool         -> match each message to the FROZEN templates (unmatched = new event type)
Detector tools      -> the 10 lines are scored as one unit by the frozen detectors (detectors.pkl)
Log Analysis agent  -> compares with the training baseline and proposes confirm / downgrade / escalate + why
Critic              -> re-checks the proposal against the facts; may send it back once
Code gate           -> every number in the text must exist in the facts
Nothing here writes any file.
"""
from __future__ import annotations

import json
import pickle
import time
from functools import lru_cache

import numpy as np
import pandas as pd

from logpulse.agents.investigator import Verdict, apply_verdict, check_proposal, rule_verdict
from logpulse.agents.llm import get_llm, model_name
from logpulse.agents.parser_agent import adapter_from_layout
from logpulse.agents.tools import mask_for_llm
from logpulse.agents.validator import check_claims, check_numbers
from logpulse.common import config
from logpulse.ingest.tags import normalise_level


@lru_cache(maxsize=8)
def bundle(dataset: str) -> dict:
    """The frozen per-dataset bundle: layout, Drain3 state, detectors, templates, training shares."""
    out, art = config.processed_dir(dataset), config.artifacts_dir(dataset)
    layout = json.loads((art / "layout.json").read_text())
    with open(art / "drain3_state.pkl", "rb") as f:
        drain = pickle.load(f)
    with open(art / "detectors.pkl", "rb") as f:
        fitted = pickle.load(f)
    thr = json.loads((art / "thresholds.json").read_text())
    tpl = pd.read_parquet(out / "templates.parquet").set_index("template_id")
    units = pd.read_parquet(out / "units.parquet", columns=["n_lines", "split"])
    counts = pd.read_parquet(out / "counts.parquet")
    tr = units["split"].eq("train").to_numpy()
    share = counts.loc[tr].drop(columns="unit_id").sum() / max(units.loc[tr, "n_lines"].sum(), 1)
    seen = set(json.loads((art / "train_templates.json").read_text()))
    return {"layout": layout, "adapter": adapter_from_layout(dataset, layout), "parser": drain["parser"],
            "new_parser": drain["new_parser"], "fitted": fitted, "thr": thr, "tpl": tpl, "share": share,
            "seen": seen, "misaligned": any(t >= 100_000 for t in seen),   # same rule as features.build_units
            "median_lines": float(units.loc[tr, "n_lines"].median())}


def _step(steps, agent, kind, decided_by, summary, detail, t0):
    steps.append({"agent": agent, "kind": kind, "decided_by": decided_by, "summary": summary, "detail": detail,
                  "seconds": round(time.perf_counter() - t0, 2)})


def detect_dataset(lines: list[str]) -> list[dict]:
    rows = []
    for ds in config.DATASETS:
        p = config.artifacts_dir(ds) / "layout.json"
        if not p.exists():
            continue
        ad = adapter_from_layout(ds, json.loads(p.read_text()))
        ok = sum(ad.split(l) is not None for l in lines)
        rows.append({"dataset": ds, "lines_split": ok, "of": len(lines)})
    return sorted(rows, key=lambda r: -r["lines_split"])


def run_live(lines: list[str], dataset: str | None = None, ask_parser_llm: bool = False) -> dict:
    lines = [l.rstrip("\r\n") for l in lines if l.strip()]
    steps, llm = [], get_llm()

    # 1. Orchestrator: route the lines to a system bundle
    t0 = time.perf_counter()
    cands = detect_dataset(lines)
    by, why = "rules", "the layout that splits the most lines"
    pick = dataset or cands[0]["dataset"]
    if dataset is None and llm is not None:
        try:
            from pydantic import BaseModel

            class Route(BaseModel):
                dataset: str
                reason: str
            r = llm.with_structured_output(Route).invoke(
                "Which system produced these log lines? Choose one dataset from the table (lines_split = how many "
                "lines its header layout can parse).\nTable: " + json.dumps(cands)
                + "\nFirst lines:\n" + mask_for_llm("\n".join(lines[:3]))[:800])
            best = cands[0]["lines_split"]
            if any(c["dataset"] == r.dataset and c["lines_split"] >= max(1, best - 1) for c in cands):
                pick, by, why = r.dataset, "llm", r.reason
            else:
                why = f"LLM chose {r.dataset}, rejected by the plan check (it cannot parse these lines)"
        except Exception as e:
            why = f"LLM failed ({str(e)[:60]}); rules choice"
    _step(steps, "Orchestrator agent", "agent", by if dataset is None else "user",
          f"Routed to **{pick}** bundle", {"candidates": cands, "reason": why if dataset is None else "chosen by user"}, t0)
    b = bundle(pick)

    # 2. Parser agent: split headers with the saved, tested layout
    t0 = time.perf_counter()
    parsed = []
    for i, l in enumerate(lines, 1):
        f = b["adapter"].split(l)
        parsed.append({"line": i, "raw": l[:220], "ok": f is not None, **({} if f is None else
                       {"ts": f.get("ts"), "component": f.get("component"), "level": normalise_level(f.get("level")),
                        "message": f.get("message", "")})})
    n_ok = sum(p["ok"] for p in parsed)
    proposal = None
    if ask_parser_llm and llm is not None:   # show the Parser agent's LLM path on these lines
        try:
            import re as _re
            from logpulse.agents.parser_agent import _propose, compile_spec
            from logpulse.ingest.adapters import Adapter
            spec = _propose(llm, pick, [mask_for_llm(l) for l in lines], None)
            pat, fmt, yr = compile_spec(spec)
            ad = Adapter(pick, _re.compile(pat), fmt, yr)
            ok_llm = sum(ad.split(l) is not None for l in lines)
            proposal = {"llm_fields": [f.model_dump() for f in spec.fields], "llm_regex": pat[:200],
                        "llm_layout_splits": f"{ok_llm}/{len(lines)}",
                        "decision": ("kept the saved layout: it passed the test on "
                                     f"{b['layout'].get('metrics', {}).get('lines_tested', 0):,} lines; an LLM layout "
                                     "is only adopted when it passes the test on the whole first chunk")}
        except Exception as e:
            proposal = {"llm_error": str(e)[:200]}
    _step(steps, "Parser agent", "agent", "llm proposal shown" if proposal else b["layout"].get("decided_by", "builtin"),
          f"Split {n_ok}/{len(lines)} headers with the saved layout (tested on "
          f"{b['layout'].get('metrics', {}).get('lines_tested', 0):,} lines)"
          + (f" · LLM proposed a layout that splits {proposal.get('llm_layout_splits', '0')}" if proposal else ""),
          {"pattern": b["layout"]["pattern"][:160], "rows": parsed, **({"llm_proposal": proposal} if proposal else {})}, t0)

    # 3. Drain3 tool: frozen templates
    t0 = time.perf_counter()
    tpl, ev = b["tpl"], []
    for p in [p for p in parsed if p["ok"]]:
        key = b["parser"].mask(p["message"])
        tid = b["parser"].match(p["message"], key)
        if tid is None:
            nid = b["new_parser"].match(p["message"], key)
            tid = None if nid is None else 100_000 + nid
        known = tid is not None and tid in tpl.index
        cat = str(tpl.at[tid, "category"]) if known else "other"
        ev.append({"line": p["line"], "message": p["message"][:160], "template_id": tid, "event": (str(tpl.at[tid, "name"]) if known else "NEW event type"),
                   "template": (str(tpl.at[tid, "text"])[:90] if known else key[:90]), "category": cat,
                   "level": p["level"], "seen_in_training": tid in b["seen"] if tid is not None else False,
                   "new_event_type": tid is None or ((tid not in b["seen"]) if b["misaligned"] else tid >= 100_000),
                   "is_error": p["level"] in ("ERROR", "FATAL") or cat == "error",
                   "is_warn": p["level"] == "WARN" or cat == "warning"})
    evdf = pd.DataFrame(ev)
    n_new = int(evdf["new_event_type"].sum()) if len(evdf) else 0
    _step(steps, "Drain3 template tool", "tool", "frozen state",
          f"{len(evdf)} lines → {evdf['template_id'].nunique() if len(evdf) else 0} event types, {n_new} lines of "
          f"NEW event types (not in the frozen templates)", {"events": ev}, t0)

    # 4. Detector tools: the lines as one unit, frozen thresholds
    t0 = time.perf_counter()
    n = float(len(evdf)) or 1.0
    cnt = evdf[evdf["seen_in_training"]].groupby("template_id").size() if len(evdf) else pd.Series(dtype=float)
    feats = {}
    for col in b["fitted"][next(iter(b["fitted"]))].__dict__.get("cols", []) or []:
        pass
    cols = sorted({c for d in b["fitted"].values() for c in getattr(d, "cols", [])})
    for c in cols:
        if c.startswith("p_T"):
            feats[c] = float(cnt.get(int(c[3:]), 0)) / n
        elif c.startswith("c_T"):
            feats[c] = float(np.log1p(cnt.get(int(c[3:]), 0)))
    n_err = int(evdf["is_error"].sum()) if len(evdf) else 0
    feats.update({"log_lines": float(np.log1p(n)), "error_rate": n_err / n,
                  "warn_rate": float(evdf["is_warn"].sum()) / n if len(evdf) else 0.0,
                  "new_templates": float(evdf.loc[evdf["new_event_type"], "template_id"].fillna(-1).nunique()) if len(evdf) else 0.0,
                  "n_error": float(n_err), "n_lines": n})
    X = pd.DataFrame([feats]).reindex(columns=sorted(set(cols) | set(feats)), fill_value=0.0).astype(np.float32)
    det = []
    for name, d in b["fitted"].items():
        s = float(d.score(X).iloc[0])
        det.append({"detector": name, "what": d.description, "score": round(s, 4), "threshold": round(float(d.threshold), 4),
                    "flag": bool(s > d.threshold), "weight": b["thr"].get(name, {}).get("severity_weight")})
    flagged = [r["detector"] for r in det if r["flag"]]
    if config.DATASETS[pick].labelled:
        conf = 1 - np.prod([1 - (r["weight"] or 0) for r in det if r["flag"]]) if flagged else 0.0
        sev = None if not flagged else "High" if conf >= 0.8 else "Medium" if conf >= 0.4 else "Low"
        rule = f"noisy-OR of validation precision = {conf:.2f}"
    else:
        sev = None if not flagged else "High" if len(flagged) >= 2 else "Medium"
        rule = f"{len(flagged)} detector(s) flagged"
    _step(steps, "Detector tools (frozen models)", "tool", "frozen thresholds",
          f"{len(flagged)} of {len(det)} detectors flag these lines → severity **{sev or 'normal'}** ({rule})",
          {"detectors": det, "note": f"10 lines scored as one unit; a typical training unit has "
                                     f"{b['median_lines']:.0f} lines"}, t0)

    # 5. Log Analysis agent: compare with baseline, propose a verdict
    t0 = time.perf_counter()
    above, below = [], []
    for tid, c in (evdf.groupby("template_id").size().items() if len(evdf) else []):
        e = float(b["share"].get(f"T{tid}", 0.0)) * n
        name = str(tpl.at[tid, "name"]) if tid in tpl.index else "NEW event type"
        cat = str(tpl.at[tid, "category"]) if tid in tpl.index else "other"
        if c >= 2 and c >= 3 * (e + 0.5):
            above.append({"event": name, "category": cat, "count": int(c), "expected": round(e, 1)})
    cmp = {"severity": sev or "Low", "lines": int(n), "error_lines": n_err, "new_event_types": int(feats["new_templates"]),
           "above_expected": above[:3], "below_expected": below, "detectors": flagged}
    facts = {"compare_to_baseline": cmp, "detectors": det, "events": ev}
    verdict, reason = rule_verdict(cmp)
    by, attempts = "rules", []
    if llm is not None:
        feedback = ""
        for attempt in (1, 2):          # one Critic round-trip
            try:
                v = llm.with_structured_output(Verdict).invoke(
                    "You are the Log Analysis agent. Decide if these log lines need attention. verdict: confirm "
                    "(real problem as flagged), downgrade (nothing broken: no error lines, no new event types), or "
                    "escalate (errors / new event types the detectors under-rate). Reason: one sentence, only numbers "
                    "from the facts.\nFacts: " + mask_for_llm(json.dumps({"anomaly_id": "live", **cmp, "detectors": det}))[:3500]
                    + feedback)
                ok, why = check_proposal(cmp, v.verdict.strip().lower())
                attempts.append({"attempt": attempt, "verdict": v.verdict, "reason": v.reason, "critic_ok": ok, "critic": why})
                if ok:
                    verdict, reason, by = v.verdict.strip().lower(), v.reason.strip(), "llm"
                    break
                feedback = f"\nCritic rejected '{v.verdict}': {why}. Try again."
            except Exception as e:
                attempts.append({"attempt": attempt, "error": str(e)[:120]})
                break
    _step(steps, "Log Analysis agent", "agent", by,
          f"Verdict **{verdict}**: {reason}", {"baseline_comparison": cmp, "llm_attempts": attempts,
                                               "verdict": verdict, "reason": reason,
                                               "model": model_name() if llm is not None else "rules"}, t0)

    # 6. Critic
    t0 = time.perf_counter()
    ok, why = check_proposal(cmp, verdict)
    rejected = sum(1 for a in attempts if a.get("critic_ok") is False)
    _step(steps, "Critic agent", "agent", "rules check",
          f"{'Accepted' if ok else 'Rejected'}: {why}" + (f" (sent {rejected} LLM proposal(s) back)" if rejected else ""),
          {"rejected_llm_proposals": [a for a in attempts if a.get("critic_ok") is False]}, t0)

    # 7. Code gate
    t0 = time.perf_counter()
    bad = check_numbers(reason, facts)
    bad = bad + check_claims(reason, cmp)  # words must match the facts too, not only numbers
    if bad:
        verdict, reason = rule_verdict(cmp)
    final, review = apply_verdict(sev, verdict, ok)
    if not sev and verdict == "escalate":
        final = "Medium"
    _step(steps, "Code gate", "gate", "code",
          ("Passed: every number and claim is in the facts" if not bad else f"Blocked {bad} → rules text used"),
          {"ungrounded_numbers": bad}, t0)
    return {"dataset": pick, "steps": steps, "severity_models": sev, "final_severity": final, "verdict": verdict,
            "needs_human_review": review, "reason": reason, "events": ev, "detectors": det}


_FILL = {"<IP>": "10.0.0.7", "<NUM>": "7", "<BLK>": "blk_7", "<HEX>": "0x7", "<HOST>": "host.example.com:80", "<*>": "x"}


def inject(lines: list[str], dataset: str | None, kind: str) -> tuple[list[str], str]:
    """Judge test: plant an anomaly into raw lines, keeping each line's header so the parser still splits it.
    error_burst: lines 4-9 get the most common training ERROR event (and level ERROR where the format has a level).
    new_event:   lines 5-7 get a message no frozen template knows. The agents are never told what was injected."""
    lines = [l.rstrip("\r\n") for l in lines if l.strip()]
    ds = dataset or detect_dataset(lines)[0]["dataset"]
    b = bundle(ds)
    pat = b["adapter"].pattern
    if kind == "error_burst":
        tpl = b["tpl"]
        err = tpl[(tpl["category"] == "error") & tpl.index.isin(list(b["seen"]))].sort_values("count", ascending=False)
        if len(err):
            msg, name = str(err.iloc[0]["text"]), str(err.iloc[0]["name"])
            for k, v in _FILL.items():
                msg = msg.replace(k, v)
        else:
            msg, name = "operation failed: unexpected error", "a generic error message"
        idx, new_msg, what = range(3, 9), msg, f"lines 4-9 now carry the training error event '{name}' with level ERROR"
    else:
        idx, new_msg = range(4, 7), "LogPulse injected: checksum mismatch in module zeta during replay"
        what = "lines 5-7 now carry a message no frozen template knows (a new event type)"
    out = list(lines)
    for i in idx:
        if i >= len(out):
            break
        m = pat.match(out[i])
        if not m:
            continue
        edits = [(m.span("message"), new_msg)]
        if kind == "error_burst" and "level" in pat.groupindex and m.group("level"):
            edits.append((m.span("level"), "ERROR"))
        s = out[i]
        for (a, z), text in sorted(edits, key=lambda e: -e[0][0]):     # right to left keeps spans valid
            s = s[:a] + text + s[z:]
        out[i] = s
    return out, f"{what} ({ds})"
