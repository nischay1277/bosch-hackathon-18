"""Trend analysis: errors, warnings, timeouts and restarts over time, and whether each is rising, steady or falling.

Code only (DuckDB over events.parquet); no model and no LLM, so every number can be traced to log lines.

* errors / warnings: the same definition the detectors use (features.events_sql: log level or template category)
* timeouts / restarts: matched on the event type's text. Stricter than templates.category for restarts: only
  something restarting, rebooting or shutting down, not every "started" or "reboot required"
* status at period i compares the last RECENT periods that have logs with the USUAL periods before them.
  It reads nothing after period i, so moving the "as of" point back shows what could have been known then.
"""
from __future__ import annotations

import re

import duckdb
import pandas as pd

from logpulse.common import config
from logpulse.detect.features import events_sql

TIMEOUT = re.compile(r"timed out|time-?out(?:exception|s\b|\b)", re.I)
RESTART = re.compile(r"\b(?:restarting|restarted|rebooting|rebooted|shutting down)\b", re.I)

METRICS = {"error": "Errors", "warn": "Warnings", "timeout": "Timeouts", "restart": "Restarts and shutdowns"}
SIZES = [("10 minutes", 600), ("1 hour", 3600), ("6 hours", 21600), ("1 day", 86400), ("1 week", 604800)]
MAX_PERIODS = 240        # the smallest period size that keeps the whole log within this many periods
RECENT = 6               # periods with logs that count as "now"
USUAL = 60               # up to this many periods with logs before them count as "usual"
MIN_USUAL = 12           # fewer than this: not enough history to judge
FACTOR = 1.5             # rising: at least 1.5x usual ...
MIN_CHANGE = 5           # ... and at least this many more lines per period (so 0.1 -> 0.3 is not "rising")


def status(values: list[int], has_logs: list[bool], i: int) -> dict:
    """Trend of one measure as known at period i (uses periods 0..i only)."""
    if sum(values[: i + 1]) == 0:
        return {"state": "none"}
    seen = [k for k in range(i + 1) if has_logs[k]]
    recent, before = seen[-RECENT:], seen[:-RECENT][-USUAL:]
    if len(before) < MIN_USUAL:
        return {"state": "short"}
    now = sum(values[k] for k in recent) / len(recent)
    usual = sum(values[k] for k in before) / len(before)
    if now >= usual * FACTOR and now - usual >= MIN_CHANGE:
        state = "rising"
    elif now <= usual / FACTOR and usual - now >= MIN_CHANGE:
        state = "falling"
    else:
        state = "steady"
    return {"state": state, "recent": round(now, 1), "usual": round(usual, 1), "from": recent[0]}


def pick_size(seconds: float) -> tuple[str, int]:
    return next((s for s in SIZES if seconds / s[1] <= MAX_PERIODS), SIZES[-1])


def trends(dataset: str) -> dict:
    templates = pd.read_parquet(config.processed_dir(dataset) / "templates.parquet", columns=["template_id", "text"])
    flags = pd.DataFrame({"template_id": templates["template_id"],
                          "is_timeout": [bool(TIMEOUT.search(t or "")) for t in templates["text"]],
                          "is_restart": [bool(RESTART.search(t or "")) for t in templates["text"]]})
    con = duckdb.connect()                       # in memory; only reads the parquet files
    con.register("flags", flags)
    con.execute(f"CREATE VIEW ev AS SELECT * FROM ({events_sql(dataset)}) e JOIN flags USING (template_id)")
    lo, hi = con.execute("SELECT min(ts), max(ts) FROM ev").fetchone()
    size, seconds = pick_size((hi - lo).total_seconds())
    df = con.execute(f"""
        SELECT time_bucket(INTERVAL '{size}', ts) AS t, count(*) AS lines,
               sum(is_error::INT) AS error, sum(is_warn::INT) AS warn,
               sum(is_timeout::INT) AS timeout, sum(is_restart::INT) AS restart
        FROM ev GROUP BY 1 ORDER BY 1""").df().set_index("t")
    con.close()
    every = pd.date_range(df.index.min(), df.index.max(), freq=pd.Timedelta(seconds=seconds))
    df = df.reindex(every, fill_value=0).astype(int)          # periods with no logs stay visible as gaps
    has_logs = [n > 0 for n in df["lines"]]
    metrics = {k: {"name": name, "total": int(df[k].sum()),
                   "status": [status(df[k].tolist(), has_logs, i) for i in range(len(df))]}
               for k, name in METRICS.items()}
    rows = [{"t": str(t)[:16], **{k: int(v) for k, v in r.items()}} for t, r in zip(df.index, df.to_dict("records"))]
    return {"system": dataset, "period": size, "recent_periods": RECENT, "rows": rows, "metrics": metrics,
            "rule": f"Recent = last {RECENT} periods with logs; usual = up to {USUAL} before them. "
                    f"Rising or falling needs {FACTOR}x and at least {MIN_CHANGE} lines per period."}
