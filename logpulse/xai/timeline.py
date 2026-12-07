"""Timeline tool: what happened around one anomaly, ordered in time, with a local baseline.

incident_timeline(dataset, anomaly_id) ->
  anomaly         the flagged window (severity, detectors, evidence ids)
  events          event types seen from `pad` minutes before to `after_min` minutes after the anomaly, with first/last time,
                  count before / during / after, and how many we would expect from the 24 h before (local baseline)
  other_anomalies other flagged windows within 6 h (same location marked)
Scope: BGL -> the anomaly's midplane; HDFS -> the anomaly's block session; others -> the whole system.
"""
from __future__ import annotations

import duckdb
import pandas as pd

from logpulse.common.config import processed_dir
from logpulse.detect.features import LOC_EXPR


def scope_of(dataset: str, unit_id: str) -> tuple[str, str]:
    """(SQL filter, human label) restricting events to the anomaly's location."""
    if dataset == "hdfs":
        return f"session_id = '{unit_id}'", f"block {unit_id}"
    if "@" in unit_id:
        loc = unit_id.split("@")[0].replace("'", "")
        return f"{LOC_EXPR} = '{loc}'", f"location {loc}"
    return "TRUE", "whole system"


def _events(dataset: str) -> str:
    return (processed_dir(dataset) / "events" / "*.parquet").as_posix()


def get_anomaly(dataset: str, anomaly_id: str) -> dict:
    a = pd.read_parquet(processed_dir(dataset) / "anomalies.parquet")
    row = a[a["anomaly_id"] == anomaly_id]
    if row.empty:
        raise KeyError(f"{anomaly_id} not in {dataset}")
    r = row.iloc[0]
    return {"anomaly_id": r["anomaly_id"], "unit_id": r["unit_id"], "start": pd.Timestamp(r["start"]),
            "end": pd.Timestamp(r["end"]), "severity": r["severity"], "detectors": list(r["detectors"]),
            "reason": r["reason"], "evidence_ids": list(r["evidence_ids"])}


def incident_timeline(dataset: str, anomaly_id: str, pad_min: int = 60, top: int = 10, after_min: int = 0) -> dict:
    """after_min = 0 by default: agents see nothing after the anomaly ends (no peeking at the future)."""
    an = get_anomaly(dataset, anomaly_id)
    where, scope = scope_of(dataset, an["unit_id"])
    s, e = an["start"], an["end"]
    lo, hi = s - pd.Timedelta(minutes=pad_min), e + pd.Timedelta(minutes=after_min)
    if dataset == "hdfs":                       # a session: its own lines, whatever their time
        lo, hi = pd.Timestamp("1970-01-01"), pd.Timestamp("2100-01-01")
    con = duckdb.connect()
    q = f"""SELECT template_id, min(ts) AS first_seen, max(ts) AS last_seen,
                   sum(CASE WHEN ts <  TIMESTAMP '{s}' THEN 1 ELSE 0 END) AS before,
                   sum(CASE WHEN ts >= TIMESTAMP '{s}' AND ts < TIMESTAMP '{e}' THEN 1 ELSE 0 END) AS during,
                   sum(CASE WHEN ts >= TIMESTAMP '{e}' THEN 1 ELSE 0 END) AS after,
                   min(line_no) AS first_line, any_value(file) AS file,
                   sum(CASE WHEN level IN ('ERROR','FATAL','FAILURE','SEVERE','Error','error') THEN 1 ELSE 0 END) AS errors
            FROM read_parquet('{_events(dataset)}')
            WHERE ts >= TIMESTAMP '{lo}' AND ts < TIMESTAMP '{hi}' AND {where} GROUP BY 1"""
    ev = con.execute(q).df()
    if dataset != "hdfs":
        h0 = lo - pd.Timedelta(hours=24)
        hist = con.execute(f"""SELECT template_id, count(*) AS n FROM read_parquet('{_events(dataset)}')
                               WHERE ts >= TIMESTAMP '{h0}' AND ts < TIMESTAMP '{lo}' AND {where} GROUP BY 1""").df()
        scale = max((e - s).total_seconds(), 60) / (24 * 3600)
        ev = ev.merge(hist, on="template_id", how="left").fillna({"n": 0})
        ev["expected_during"] = (ev["n"] * scale).round(1)
    else:
        ev["expected_during"] = None
    tpl = pd.read_parquet(processed_dir(dataset) / "templates.parquet").set_index("template_id")
    ev["lift"] = ev["during"] / (ev["expected_during"].fillna(0).astype(float) + 1)
    ev = ev.sort_values(["lift", "during"], ascending=False).head(top).sort_values("first_seen")
    events = []
    for r in ev.itertuples():
        tid = int(r.template_id)
        known = tid in tpl.index
        events.append({"event_id": f"T{tid}", "name": str(tpl.at[tid, "name"]) if known and tpl.at[tid, "name"] else f"T{tid}",
                       "text": str(tpl.at[tid, "text"])[:90] if known else "NEW event type",
                       "category": str(tpl.at[tid, "category"]) if known else "other",
                       "new_type": tid >= 100_000, "first_seen": str(r.first_seen), "last_seen": str(r.last_seen),
                       "before": int(r.before), "during": int(r.during), "after": int(r.after), "errors": int(r.errors),
                       "expected_during": None if r.expected_during is None or pd.isna(r.expected_during) else float(r.expected_during),
                       "first_line": f"{r.file}:{int(r.first_line)}"})
    a = pd.read_parquet(processed_dir(dataset) / "anomalies.parquet", columns=["anomaly_id", "unit_id", "start", "severity"])
    near = a[(a["start"] >= s - pd.Timedelta(hours=6)) & (a["start"] <= e + pd.Timedelta(hours=6)) & (a["anomaly_id"] != anomaly_id)]
    near = near.assign(gap=(near["start"] - s).abs()).sort_values("gap").head(10)
    loc = an["unit_id"].split("@")[0] if "@" in an["unit_id"] else None
    others = [{"anomaly_id": r.anomaly_id, "start": str(r.start), "severity": r.severity,
               "same_location": bool(loc and r.unit_id.startswith(loc + "@"))} for r in near.itertuples()]
    return {"dataset": dataset, "scope": scope, "anomaly": {**an, "start": str(s), "end": str(e)},
            "window": {"from": str(lo) if dataset != "hdfs" else "whole session", "to": str(hi) if dataset != "hdfs" else ""},
            "events": events, "other_anomalies": others}
