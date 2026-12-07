"""Read tools the Log Analysis agent calls. They compute; the agent only decides and words things.
All reads are DuckDB/pandas over the pipeline's files (read-only)."""
from __future__ import annotations

import json

import duckdb
import pandas as pd

from logpulse.common import config
from logpulse.common.schema import AnomalyReport, Anomaly, Counterfactual, Evidence, ShapItem

SEV_RANK = {"High": 0, "Medium": 1, "Low": 2}


def load_profile(dataset: str) -> dict:
    return json.loads((config.processed_dir(dataset) / "profile.json").read_text())


def top_anomalies(dataset: str, k: int = 5) -> pd.DataFrame:
    """Highest-severity anomalies outside the training period (train units fit the baseline, so we report val+test)."""
    out = config.processed_dir(dataset)
    an = pd.read_parquet(out / "anomalies.parquet")
    units = pd.read_parquet(out / "units.parquet", columns=["unit_id", "split"])
    an = an.merge(units, on="unit_id", how="left")
    an = an[an["split"] != "train"].assign(_r=lambda d: d["severity"].map(SEV_RANK))
    return an.sort_values(["_r", "score", "start"], ascending=[True, False, True]).head(k).drop(columns="_r")


def anomaly_report(dataset: str, row: pd.Series) -> AnomalyReport:
    out = config.processed_dir(dataset)
    ev = pd.read_parquet(out / "evidence.parquet")
    ev = ev[ev["evidence_id"].isin(list(row["evidence_ids"]))]
    expl = json.loads((out / "explanations.json").read_text()).get(row["anomaly_id"], {})
    cf = expl.get("counterfactual")
    return AnomalyReport(
        dataset=dataset,
        anomaly=Anomaly(**{k: (list(row[k]) if k in ("detectors", "evidence_ids") else row[k])
                           for k in Anomaly.model_fields}),
        evidence=[Evidence(**r) for r in ev.to_dict("records")],
        shap_top_k=[ShapItem(**s) for s in expl.get("shap", [])],
        counterfactual=Counterfactual(**cf) if cf else None)


def _unit_cond(dataset: str, row) -> str:
    from logpulse.detect.features import unit_condition
    return unit_condition(dataset, row)


def affected_components(dataset: str, anomalies: pd.DataFrame, k: int = 5) -> list[dict]:
    """Components with the most error lines inside the flagged units (all lines if there are no error lines)."""
    if anomalies.empty:
        return []
    out = config.processed_dir(dataset)
    con = duckdb.connect()
    ev, tpl = (out / "events" / "*.parquet").as_posix(), (out / "templates.parquet").as_posix()
    conds = " OR ".join(f"({_unit_cond(dataset, r)})" for _, r in anomalies.iterrows())
    df = con.execute(f"""
        SELECT e.component, count(*) AS lines,
               sum(CASE WHEN e.level IN ('ERROR','FATAL') OR t.category = 'error' THEN 1 ELSE 0 END)::BIGINT AS error_lines
        FROM read_parquet('{ev}') e JOIN read_parquet('{tpl}') t USING (template_id)
        WHERE {conds} GROUP BY 1 ORDER BY error_lines DESC, lines DESC LIMIT {k}""").df()
    return df.to_dict("records")


def early_signals(dataset: str, k: int = 3, min_lift: float = 3.0) -> list[dict]:
    """Event types over-represented in the unit right BEFORE High anomalies, compared with training.
    HDFS sessions are not time windows, so there we report the event types over-represented inside flagged sessions."""
    out = config.processed_dir(dataset)
    units = pd.read_parquet(out / "units.parquet", columns=["unit_id", "split", "n_lines"])
    counts = pd.read_parquet(out / "counts.parquet")
    an = pd.read_parquet(out / "anomalies.parquet", columns=["unit_id", "severity"])
    high = units.index[units["unit_id"].isin(an.loc[an["severity"] == "High", "unit_id"]) & units["split"].ne("train")]
    from logpulse.detect.features import UNIT_MODE
    if dataset in UNIT_MODE:      # sessions / per-node windows: the previous row is not the previous time step
        rows, kind = list(high), "inside flagged units"
    else:
        rows, kind = [i - 1 for i in high if i - 1 >= 0 and (i - 1) not in set(high)], "in the window before"
    if not rows:
        return []
    C = counts.drop(columns="unit_id")
    tr = units["split"].eq("train").to_numpy()
    base = C[tr].sum() / max(units.loc[tr, "n_lines"].sum(), 1)
    pre = C.iloc[rows].sum() / max(units.iloc[rows]["n_lines"].sum(), 1)
    support = (C.iloc[rows] > 0).sum()
    lift = (pre / base.where(base > 0)).dropna()
    lift = lift[(lift >= min_lift) & (support[lift.index] >= 3)].sort_values(ascending=False).head(k)
    texts = pd.read_parquet(out / "templates.parquet").set_index("template_id")["text"]
    return [{"template": c, "text": str(texts.get(int(c[1:]), ""))[:100], "lift": round(float(v), 1),
             "seen_in": int(support[c]), "of": len(rows), "where": kind} for c, v in lift.items()]
