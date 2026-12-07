"""On-call replay: LogPulse walks through a stretch of past logs as if it were live and acts on its own.

Who decides what:
  code     triggers: a High anomaly starts an investigation; a risk-band change is announced
  code     grouping: a High anomaly at the same location within 60 min of an open incident is attached to it
           (no duplicate investigation); a budget caps investigations per replay (LLM time)
  agents   the incident team (Correlation -> Prediction -> Advisor) runs by itself on each new incident
  human    every proposed action lands in an approval inbox; nothing executes
The replay only reads data that existed at each moment: the incident team never sees logs after the anomaly.
"""
from __future__ import annotations

import pandas as pd

from logpulse.agents.incident import stream_incident
from logpulse.common import config

GROUP_MIN = 60
MAX_QUIET_LINES = 25          # cap on printed "attached / queued / medium" lines


def _location(dataset: str, unit_id: str) -> str:
    return unit_id.split("@")[0] if (dataset == "bgl" and "@" in unit_id) else "system"


def busiest_period(dataset: str, hours: int = 6) -> pd.Timestamp:
    a = pd.read_parquet(config.processed_dir(dataset) / "anomalies.parquet", columns=["start", "severity"])
    h = a[a["severity"] == "High"]
    if h.empty:
        return a["start"].min().floor(f"{hours}h")
    return h["start"].dt.floor(f"{hours}h").value_counts().idxmax()


def replay(dataset: str, start, hours: int = 6, max_investigations: int = 3, use_llm: bool = True):
    s = pd.Timestamp(start)
    e = s + pd.Timedelta(hours=hours)
    an = pd.read_parquet(config.processed_dir(dataset) / "anomalies.parquet",
                         columns=["anomaly_id", "unit_id", "start", "severity", "reason"])
    an = an[(an["start"] >= s) & (an["start"] < e)].sort_values("start")
    events = [(r.start, 1, "anomaly", r) for r in an.itertuples()]
    rp = config.processed_dir(dataset) / "risk.parquet"
    if rp.exists():
        r = pd.read_parquet(rp)
        tcol = "slot" if "slot" in r.columns else "start"
        r = r[(r[tcol] >= s) & (r[tcol] < e)].sort_values(tcol)
        prev = None
        for row in r.itertuples():
            band = getattr(row, "band")
            if band != prev:
                events.append((getattr(row, tcol), 0, "risk", (prev, band)))
                prev = band
    events.sort(key=lambda x: (x[0], x[1]))
    yield {"ts": str(s), "who": "On-call loop", "by": "code",
           "text": f"Replaying {dataset} from {s} for {hours} h: {len(an)} anomalies "
                   f"({int((an['severity'] == 'High').sum())} High), budget {max_investigations} investigations"}
    open_inc, inbox, stats, quiet = [], [], {"investigated": 0, "attached": 0, "queued": 0, "medium_or_low": 0}, 0
    for ts, _, kind, p in events:
        if kind == "risk":
            old, new = p
            if old is not None:
                yield {"ts": str(ts), "who": "Risk tool", "by": "code", "text": f"risk band {old} → {new}"}
            continue
        if p.severity != "High":
            stats["medium_or_low"] += 1
            continue
        loc = _location(dataset, p.unit_id)
        near = [i for i in open_inc if i["loc"] == loc and (ts - i["ts"]) <= pd.Timedelta(minutes=GROUP_MIN)]
        if near:
            near[-1]["attached"] += 1
            near[-1]["ts"] = ts                      # the incident is still active
            stats["attached"] += 1
            if quiet < MAX_QUIET_LINES:
                quiet += 1
                yield {"ts": str(ts), "who": "On-call loop", "by": "code",
                       "text": f"High anomaly {p.anomaly_id} attached to open incident {near[-1]['anomaly_id']} "
                               f"(same {'location' if loc != 'system' else 'system'}, within {GROUP_MIN} min)"}
            continue
        if stats["investigated"] >= max_investigations:
            stats["queued"] += 1
            if quiet < MAX_QUIET_LINES:
                quiet += 1
                yield {"ts": str(ts), "who": "On-call loop", "by": "code",
                       "text": f"High anomaly {p.anomaly_id} queued for a human (investigation budget reached)"}
            continue
        stats["investigated"] += 1
        yield {"ts": str(ts), "who": "On-call loop", "by": "code",
               "text": f"New incident: High anomaly {p.anomaly_id} at {loc}. Handing it to the incident team."}
        tid, st, waiting = None, {}, False
        for k, x in stream_incident(dataset, p.anomaly_id, use_llm=use_llm):
            if k == "step":
                yield {"ts": str(ts), "who": x["name"], "by": x["by"], "text": x["summary"], "kind": x["kind"]}
            else:
                tid, st, waiting = x
        open_inc.append({"anomaly_id": p.anomaly_id, "loc": loc, "ts": ts, "attached": 0, "thread_id": tid})
        if waiting and st.get("proposals"):
            inbox.append({"thread_id": tid, "anomaly_id": p.anomaly_id, "at": str(ts), "summary": st.get("summary", ""),
                          "proposals": st["proposals"], "withheld": st.get("withheld", [])})
    yield {"ts": str(e), "who": "On-call loop", "by": "code", "kind": "end",
           "text": f"Replay done: {stats['investigated']} investigated, {stats['attached']} attached to open incidents, "
                   f"{stats['queued']} queued for a human, {stats['medium_or_low']} Medium/Low logged only; "
                   f"{sum(len(i['proposals']) for i in inbox)} action(s) waiting for approval",
           "inbox": inbox, "stats": stats,
           "incidents": [{k: i[k] for k in ("anomaly_id", "loc", "attached", "thread_id")} | {"ts": str(i["ts"])} for i in open_inc]}
