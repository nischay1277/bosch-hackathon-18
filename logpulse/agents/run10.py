"""Run the whole Milestone 3 chain on a handful of pasted log lines (the "10 log lines" page).

parser (which system? which event type?) -> log analysis (rare? new? inside a known alert?) -> correlation (lagged test
between the event types found) -> prediction (risk band at that time) -> forecasting (what to watch for, checked
afterwards) -> recommendation (runbook or "no action"). Code tools only: every number comes from our data.
"""
from __future__ import annotations

import json
import pickle
import random
import re
import time
from functools import lru_cache

import pandas as pd

from logpulse.agents import runbooks
from logpulse.common import config
from logpulse.detect.predict import risk_now
from logpulse.ingest.adapters import get_adapter
from logpulse.xai.causal import lagged_link, next_appearance

SYSTEMS = ["openssh", "bgl", "hdfs", "proxifier", "healthapp", "windows"]
NEW_OFFSET = 100_000
EVIDENCE_LINE = re.compile(r"(?:^| \| )(\d+): ")


@lru_cache(maxsize=6)
def _parser(ds: str):
    with open(config.artifacts_dir(ds) / "drain3_state.pkl", "rb") as f:     # our own frozen bundle (written by ingest/store.py)
        return pickle.load(f)


@lru_cache(maxsize=6)
def _templates(ds: str) -> pd.DataFrame:
    t = pd.read_parquet(config.processed_dir(ds) / "templates.parquet", columns=["template_id", "text", "count", "name"])
    return t.set_index("template_id")


def _name(ds: str, tid: int | None) -> str:
    t = _templates(ds)
    if tid is None or tid not in t.index:
        return "NEW event type" if tid is None or tid >= NEW_OFFSET else f"T{tid}"
    n = t.at[tid, "name"]
    return str(n) if n else f"T{tid}"


def detect_system(lines: list[str]) -> dict:
    """The adapter whose header layout fits the most lines wins."""
    fits = {ds: sum(get_adapter(ds).split(l) is not None for l in lines) for ds in SYSTEMS}
    best = max(fits, key=fits.get)
    return {"system": best, "fits": fits}


def sample(ds: str, kind: str = "alert", n: int = 10, seed: int | None = None) -> list[str]:
    """10 lines to try: from a random serious alert's evidence, or 10 consecutive lines from a random place in the log."""
    rnd = random.Random(seed)
    from logpulse.ingest.archive import LineReader
    if kind == "alert":
        ev = pd.read_parquet(config.processed_dir(ds) / "evidence.parquet")
        ev = ev[ev["kind"] == "log_lines"]
        firsts = [(int(m.group(1)), s) for s in ev["summary"].astype(str) if (m := EVIDENCE_LINE.search(s))]
        near = [x for x in firsts if x[0] <= 2_000_000] or firsts  # prefer alerts early enough to re-read the archive quickly
        start, s = near[rnd.randrange(len(near))]
        got = LineReader(config.DATASETS[ds]).fetch(set(range(start, start + n)))   # 10 consecutive raw lines from where
        if len(got) >= n:                                                          # the alert's evidence starts (~5 s on BGL)
            return [got[k] for k in sorted(got)]
        parts = EVIDENCE_LINE.split(s)[1:]                       # fallback: the evidence lines themselves
        return [parts[i + 1].strip() for i in range(0, len(parts) - 1, 2)][:n]
    start = rnd.randrange(1, 300_000)                            # early in the file, so the archive read stays fast
    got = LineReader(config.DATASETS[ds]).fetch(set(range(start, start + n)))
    return [got[k] for k in sorted(got)]


def stream(lines: list[str], system: str | None = None, upto: str | None = None):
    """Yields (stage, result) as each stage finishes (the live page streams these; run() collects them).
    upto="log_analysis" stops after the first two agents (the Parser page)."""
    t0 = time.perf_counter()
    lines = [l.rstrip() for l in lines if l.strip()][:20]
    det = detect_system(lines)
    ds = system if system in SYSTEMS else det["system"]
    yield "read", {"system": ds, "detected": det, "n_lines": len(lines)}
    ad, st = get_adapter(ds), _parser(ds)
    parser, newp = st["parser"], st["new_parser"]
    t_from = pd.Timestamp(json.loads((config.processed_dir(ds) / "profile.json").read_text())["time_from"])
    rows = []
    for i, l in enumerate(lines, 1):
        f = ad.split(l)
        if f is None:
            rows.append({"n": i, "fits": False, "text": l})
            continue
        msg = f["message"]
        tid = parser.match(msg)
        if tid is None:
            m = newp.match(msg)
            tid = NEW_OFFSET + m if m is not None else None
        try:
            t = pd.Timestamp(ad.parse_ts(f["ts"]))
            if ad.assumed_year and t < t_from:                   # no year in the line: the log crossed New Year
                t += pd.DateOffset(years=1)
            ts = str(t)
        except Exception:
            ts = None
        tt = _templates(ds)
        rows.append({"n": i, "fits": True, "ts": ts, "component": f.get("component"), "level": f.get("level"),
                     "tid": tid, "event": _name(ds, tid), "text": l, "message": msg, "masked": parser.mask(msg),
                     "template": str(tt.at[tid, "text"]) if tid is not None and tid in tt.index else None})
    ok = [r for r in rows if r["fits"]]
    times = sorted(r["ts"] for r in ok if r["ts"])
    last = times[-1] if times else None
    yield "parse", {"lines": rows}

    # 1. parser
    yield "parser", {"says": f"{len(ok)} of {len(rows)} lines fit the {ds} layout; "
                                      f"{len({r['tid'] for r in ok})} event types.",
                              "auto": system not in SYSTEMS}

    # 2. log analysis: how common is each event type, any new ones, inside a known serious alert?
    tpl, total = _templates(ds), int(_templates(ds)["count"].sum())
    kinds = []
    for tid in dict.fromkeys(r["tid"] for r in ok):
        share = (float(tpl.at[tid, "count"]) / total) if tid is not None and tid in tpl.index else 0.0
        kinds.append({"event": _name(ds, tid), "tid": tid, "here": sum(r["tid"] == tid for r in ok),
                      "share_pct": round(share * 100, 3), "new": tid is None or tid >= NEW_OFFSET, "rare": share < 0.001})
    errors = sum(1 for r in ok if str(r.get("level") or "").upper() in ("ERROR", "FATAL", "SEVERE", "FAILURE", "CRITICAL"))
    inside = None
    if times:
        an = pd.read_parquet(config.processed_dir(ds) / "anomalies.parquet",
                             columns=["anomaly_id", "start", "end", "severity", "reason", "detectors"])
        a, b = pd.Timestamp(times[0]), pd.Timestamp(times[-1])
        hit = an[(an["start"] <= b) & (an["end"] >= a)].sort_values("severity")
        if len(hit):
            h = hit.iloc[0]
            inside = {"anomaly_id": h.anomaly_id, "severity": h.severity, "start": str(h.start)[:16],
                      "detectors": [str(d) for d in h.detectors], "reason": str(h.reason)}
    unusual = [k for k in kinds if k["new"] or k["rare"]]
    verdict = "anomaly" if (inside and inside["severity"] == "High") or any(k["new"] for k in kinds) else \
              "worth a look" if unusual or errors or inside else "normal"
    yield "log_analysis", {"verdict": verdict, "kinds": kinds, "errors": errors, "inside_alert": inside,
                                    "says": (f"{len(unusual)} rare or new event types, {errors} error-level lines. "
                                             + (f"These lines fall inside {inside['severity']} alert {inside['anomaly_id']}."
                                                if inside else "No alert was raised at this time."))}

    if upto == "log_analysis":
        prof = json.loads((config.processed_dir(ds) / "profile.json").read_text())
        yield "grouping", {"unit_type": prof.get("unit_type"), "window": prof.get("window"),
                           "templates_learned": prof.get("templates_learned")}
        yield "done", {"seconds": round(time.perf_counter() - t0, 1)}
        return

    # 3. correlation: lagged test between the event types, in order of first appearance
    order = [k for k in kinds if k["tid"] is not None and k["tid"] < NEW_OFFSET][:5]
    links, tested = [], 0
    if last and len(order) >= 2:
        for i in range(len(order)):
            for j in range(i + 1, len(order)):
                if tested >= 6:
                    break
                tested += 1
                r = lagged_link(ds, f"T{order[i]['tid']}", f"T{order[j]['tid']}", until=last)
                if r.get("significant"):
                    links.append({"a": order[i]["event"], "b": order[j]["event"], "ta": order[i]["tid"], "tb": order[j]["tid"],
                                  "lag_min": r.get("lag_min"), "lift": r.get("lift"), "p_value": r.get("p_value")})
    yield "correlation", {"tested": tested, "links": links,
                                   "says": (f"{len(links)} of {tested} pairs pass (A before B, p < 0.01, lift ≥ 1.5)." if tested
                                            else "Fewer than 2 known event types with times: nothing to test.")}

    # 4. prediction: risk band at the time of the last line
    if ds == "hdfs":
        pred = {"band": None, "says": "HDFS is checked block by block: there is no time-based risk."}
    elif last:
        r = risk_now(ds, at=last)
        pred = {"band": r.get("band"), "risk": r.get("risk"), "kind": r.get("kind"), "at": r.get("at"),
                "says": f"Risk at {str(r.get('at'))[:16]}: {r.get('band', 'n/a')} ({r.get('kind', r.get('reason', ''))})."}
    else:
        pred = {"band": None, "says": "No timestamps in these lines: no risk band."}
    yield "prediction", pred

    # 5. forecasting: B to watch for after A, checked against the log after the last line
    checks = []
    for l in links[:3]:
        within = min(60, int(l["lag_min"] or 1) + 10)
        x = next_appearance(ds, f"T{l['tb']}", last, within)
        checks.append({"watch": l["b"], "after": l["a"], "within_min": within, "appeared": x["appeared"],
                       "first_at": x["first_at"], "base_rate": x["base_rate"]})
    yield "forecasting", {"checks": checks,
                                   "says": (f"{sum(c['appeared'] for c in checks)} of {len(checks)} forecasts came true in the log after these lines."
                                            if checks else "No kept link, so no forecast.")}

    # 6. recommendation: runbook search on what was seen
    res = runbooks.search_runbooks(" ".join(k["event"] for k in kinds) + " " + " ".join(r["text"] for r in ok), ds)
    if res["abstain"] or verdict == "normal":
        rec = {"actions": [], "says": "No action: " + (res.get("why") if res["abstain"] else "these lines look normal") + "."}
    else:
        best = res["results"][0]
        rec = {"runbook": best["title"], "actions": [{k: a[k] for k in ("action_id", "action", "impact", "risk")} for a in best["actions"][:3]],
               "says": f"Runbook \"{best['title']}\" fits (score {best['score']}). Nothing runs until a person approves."}
    yield "recommendation", rec
    yield "done", {"seconds": round(time.perf_counter() - t0, 1)}


PROFILE_KEYS = ("file", "lines_read", "time_from", "time_to", "time_span", "components", "top_components", "levels",
                "templates_learned", "unit_type", "window", "labelled", "label_ratio_lines", "header_split_pct", "error_lines")


def stream_all(lines: list[str], system: str | None = None):
    """stream() plus Milestone 1's system profile and Milestone 2's SHAP + counterfactual for the alert the lines
    fall in. Used by the website's live run page and by `python -m logpulse.cli lines`."""
    for stage, r in stream(lines, system):
        yield stage, r
        if stage == "read":
            prof = json.loads((config.processed_dir(r["system"]) / "profile.json").read_text())
            yield "profile", {k: prof.get(k) for k in PROFILE_KEYS}
            ds = r["system"]
        if stage == "log_analysis" and r.get("inside_alert"):
            from logpulse.xai.explain import explain
            yield "explain", explain(ds, r["inside_alert"]["anomaly_id"])


def run(lines: list[str], system: str | None = None, upto: str | None = None) -> dict:
    """The whole chain in one result: {system, detected, lines, steps: {parser, log_analysis, ...}, seconds}."""
    out = {"system": None, "detected": None, "lines": [], "steps": {}}
    for stage, r in stream(lines, system, upto):
        if stage == "read":
            out.update(system=r["system"], detected=r["detected"])
        elif stage == "parse":
            out["lines"] = r["lines"]
        elif stage == "grouping":
            out["grouping"] = r
        elif stage == "done":
            out["seconds"] = r["seconds"]
        else:
            out["steps"][stage] = r
    return out


if __name__ == "__main__":
    for ds in SYSTEMS:
        ls = sample(ds, "alert", seed=1)
        r = run(ls)
        print(ds, "->", r["system"], r["seconds"], "s |", " | ".join(f"{k}: {v['says']}" for k, v in r["steps"].items())[:600])
