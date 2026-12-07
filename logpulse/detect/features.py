"""Units (HDFS block sessions or time windows), the count table, and the train baseline.

Writes data/processed/<ds>/units.parquet + counts.parquet and artifacts/<ds>/baseline.json.
Reads events with DuckDB; the pipeline is the only writer.
"""
from __future__ import annotations

import json

import duckdb
import pandas as pd

from logpulse.common import config
from logpulse.common.schema import UNITS_COLUMNS
from logpulse.ingest.parser import NEW_TEMPLATE_OFFSET

WINDOWS = {"10s": "10 seconds", "30s": "30 seconds", "1min": "1 minute", "5min": "5 minutes", "15min": "15 minutes", "30min": "30 minutes",
           "1h": "1 hour", "3h": "3 hours", "6h": "6 hours", "1D": "1 day"}
MAX_WINDOWS = 6000          # pick the smallest window that gives at most this many non-empty windows
MIN_WINDOWS = 500           # sub-minute windows only for bursty logs where 1-minute windows give fewer than this
SUB_MINUTE = ("10s", "30s")
BASELINE_METRICS = ["n_lines", "n_error", "n_warn", "error_rate", "n_new_templates"]


def load_features(dataset: str) -> tuple[pd.DataFrame, pd.DataFrame]:
    """(units, X): one row per unit. For every event type seen in training: its share of the unit (p_T*) and its
    log count (c_T*); shares alone get diluted when one event repeats (a hot HDFS block served 203 times made
    every other event look 'missing'). Plus rates and raw counts."""
    import numpy as np
    out = config.processed_dir(dataset)
    units = pd.read_parquet(out / "units.parquet")
    counts = pd.read_parquet(out / "counts.parquet")
    tt = config.artifacts_dir(dataset) / "train_templates.json"
    seen = set(json.loads(tt.read_text())) if tt.exists() else None
    learned = [c for c in counts.columns if c.startswith("T")
               and (int(c[1:]) in seen if seen is not None else int(c[1:]) < NEW_TEMPLATE_OFFSET)]
    n = units["n_lines"].to_numpy(dtype=np.float32)
    C = counts[learned].to_numpy(dtype=np.float32)
    X = pd.concat([pd.DataFrame(C / n[:, None], columns=[f"p_{c}" for c in learned]),
                   pd.DataFrame(np.log1p(C), columns=[f"c_{c}" for c in learned])], axis=1)
    X["log_lines"] = np.log1p(n)
    X["error_rate"] = units["n_error"].to_numpy(dtype=np.float32) / n
    X["warn_rate"] = units["n_warn"].to_numpy(dtype=np.float32) / n
    X["new_templates"] = units["n_new_templates"].to_numpy(dtype=np.float32)
    X["n_error"] = units["n_error"].to_numpy(dtype=np.float32)
    X["n_lines"] = n
    return units, X


def events_sql(dataset: str) -> str:
    """Events joined with their template category -> is_error / is_warn / is_new per line."""
    p = config.processed_dir(dataset)
    return f"""
        SELECT e.*, (e.level IN ('ERROR', 'FATAL') OR t.category = 'error') AS is_error,
               (e.level = 'WARN' OR t.category = 'warning') AS is_warn,
               e.template_id >= {NEW_TEMPLATE_OFFSET} AS is_new
        FROM read_parquet('{(p / 'events' / '*.parquet').as_posix()}') e
        JOIN read_parquet('{(p / 'templates.parquet').as_posix()}') t USING (template_id)
        WHERE e.ts IS NOT NULL"""


def pick_window(con, dataset: str) -> str:
    def n_windows(name):
        return con.execute(f"SELECT count(DISTINCT time_bucket(INTERVAL '{WINDOWS[name]}', ts)) FROM ev").fetchone()[0]
    for name in WINDOWS:
        if name in SUB_MINUTE:
            continue
        if n_windows(name) <= MAX_WINDOWS:
            if name == "1min" and n_windows(name) < MIN_WINDOWS:      # bursty log (Windows CBS): go finer
                for fine in reversed(SUB_MINUTE):
                    if n_windows(fine) >= MIN_WINDOWS or fine == SUB_MINUTE[0]:
                        return fine
            return name
    return "1D"


def chrono_split(n: int) -> list[str]:
    a, b = int(n * config.SPLIT["train"]), int(n * (config.SPLIT["train"] + config.SPLIT["val"]))
    return ["train" if i < a else "val" if i < b else "test" for i in range(n)]


UNIT_MODE = {"hdfs": "session", "bgl": "node_window"}     # everything else: global time windows
# BGL location = midplane (rack-midplane, e.g. R02-M1 = 512 compute nodes); per single node gave 2M sparse units
LOC_EXPR = "coalesce(nullif(regexp_extract(session_id, '^(R[0-9]+-M[0-9])', 1), ''), session_id)"


def unit_condition(dataset: str, row) -> str:
    """SQL condition (events alias e) selecting the lines of one unit."""
    mode = UNIT_MODE.get(dataset, "window")
    if mode == "session":
        return f"e.session_id = '{row['unit_id']}'"
    cond = f"e.ts >= TIMESTAMP '{row['start']}' AND e.ts < TIMESTAMP '{row['end']}'"
    if mode == "node_window":
        cond += f" AND {LOC_EXPR.replace('session_id', 'e.session_id')} = '{str(row['unit_id']).split('@')[0]}'"
    return cond


def build_units(dataset: str, log=print) -> dict:
    con = duckdb.connect()
    con.execute(f"CREATE VIEW ev AS {events_sql(dataset)}")
    mode = UNIT_MODE.get(dataset, "window")
    if mode == "session":
        unit_type, window = "session", None
        key, where, start, end = "session_id", "WHERE session_id IS NOT NULL", "min(ts)", "max(ts)"
    else:
        unit_type, window = ("node_window" if mode == "node_window" else "window"), pick_window(con, dataset)
        interval = WINDOWS[window]
        con.execute(f"CREATE OR REPLACE VIEW ev AS SELECT *, time_bucket(INTERVAL '{interval}', ts) AS bucket "
                    f"FROM ({events_sql(dataset)})")
        if mode == "node_window":
            key, where = f"{LOC_EXPR} || '@' || CAST(bucket AS VARCHAR)", "WHERE session_id IS NOT NULL"
        else:
            key, where = "bucket", ""
        start, end = "min(bucket)", f"min(bucket) + INTERVAL '{interval}'"
    units = con.execute(f"""
        SELECT CAST({key} AS VARCHAR) AS unit_id, '{unit_type}' AS unit_type, {start} AS start, {end} AS "end",
               count(*) AS n_lines, sum(is_error::INT)::BIGINT AS n_error, sum(is_warn::INT)::BIGINT AS n_warn,
               0 AS n_new_templates, max(label) AS label
        FROM ev {where} GROUP BY {key} ORDER BY start, unit_id""").df()
    units["split"] = chrono_split(len(units))

    counts = con.execute(f"""SELECT CAST({key} AS VARCHAR) AS unit_id, template_id, count(*) AS n
                             FROM ev {where} GROUP BY 1, 2""").df()
    # "new event type" = a template created after the Drain3 freeze; D1's limit comes from validation.
    # Features (p_/c_) use only templates seen in training units.
    train_ids = set(units.loc[units["split"] == "train", "unit_id"])
    seen = set(counts.loc[counts["unit_id"].isin(train_ids), "template_id"])
    # Drain3 freezes at 60% of the LINES; the split is by TIME. If post-freeze templates already occur inside
    # training units (log not in time order: BGL, Proxifier), the freeze is not the train boundary, so there
    # "new" = not seen in any training unit. Otherwise "new" = created after the freeze. Decided from train only.
    misaligned = bool(((counts["template_id"] >= NEW_TEMPLATE_OFFSET) & counts["unit_id"].isin(train_ids)).any())
    is_new = ~counts["template_id"].isin(seen) if misaligned else counts["template_id"] >= NEW_TEMPLATE_OFFSET
    log(f"[{dataset}] new event type = {'not seen in a training unit' if misaligned else 'created after the Drain3 freeze'}"
        f" (post-freeze templates inside training units: {misaligned})")
    new = counts[is_new].groupby("unit_id")["template_id"].nunique()
    units["n_new_templates"] = units["unit_id"].map(new).fillna(0).astype("int64")
    units = units[UNITS_COLUMNS]
    (config.artifacts_dir(dataset) / "train_templates.json").write_text(json.dumps(sorted(int(t) for t in seen)))

    wide = counts.pivot_table(index="unit_id", columns="template_id", values="n", fill_value=0, aggfunc="sum")
    wide.columns = [f"T{c}" for c in wide.columns]
    wide = wide.reindex(units["unit_id"]).fillna(0).astype("int32").reset_index()

    out = config.processed_dir(dataset)
    units.to_parquet(out / "units.parquet", index=False)
    wide.to_parquet(out / "counts.parquet", index=False)

    train = units[units["split"] == "train"].assign(error_rate=lambda d: d["n_error"] / d["n_lines"])
    baseline = {"unit_type": unit_type, "window": window,
                "units_per_split": units["split"].value_counts().to_dict(),
                "metrics": {m: {"median": float(train[m].median()),
                                "mad": float((train[m] - train[m].median()).abs().median())} for m in BASELINE_METRICS}}
    (config.artifacts_dir(dataset) / "baseline.json").write_text(json.dumps(baseline, indent=2))
    log(f"[{dataset}] units: {len(units):,} {unit_type}s"
        + (f" ({window} windows)" if window else "") + f", split {baseline['units_per_split']}, "
        f"{wide.shape[1] - 1} template columns")
    return baseline
