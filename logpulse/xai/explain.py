"""Why the detector flagged one alert.

SHAP: which features pushed the model's score up for this unit.
Counterfactual: set the top feature back to its training median and score again; does the alert go away?

The pipeline stores this for the top 30 alerts (explanations.json). Any other alert is computed here on demand with
the same frozen detector (artifacts/<system>/detectors.pkl) and the same functions, so the numbers match.
Read-only: nothing is written.
"""
from __future__ import annotations

import json
import pickle
from functools import lru_cache

import pandas as pd

from logpulse.common import config
from logpulse.detect.features import load_features
from logpulse.detect.run import _counterfactual, _shap_top

MODELS = ("LGBM", "D5")          # the model-based detectors SHAP can explain (LightGBM, IsolationForest)


@lru_cache(maxsize=2)
def _ctx(dataset: str):
    units, X = load_features(dataset)
    with open(config.artifacts_dir(dataset) / "detectors.pkl", "rb") as f:
        fitted = pickle.load(f)
    tpl = pd.read_parquet(config.processed_dir(dataset) / "templates.parquet", columns=["template_id", "text", "name"])
    names = {int(r.template_id): (r.name or str(r.text)[:60]) for r in tpl.itertuples()}
    return units, X, fitted, units["split"].eq("train").to_numpy(), names


def label(feature: str, names: dict) -> str:
    """p_T12 -> share of <event type>, c_T12 -> count of <event type>; other features keep their column name."""
    if feature[:3] in ("p_T", "c_T") and feature[3:].isdigit():
        what = "share of lines" if feature[0] == "p" else "count (log scale)"
        return f"{names.get(int(feature[3:]), feature[2:])}: {what}"
    return feature


def explain(dataset: str, anomaly_id: str) -> dict:
    out = config.processed_dir(dataset)
    an = pd.read_parquet(out / "anomalies.parquet", columns=["anomaly_id", "unit_id", "detectors"])
    a = an[an["anomaly_id"] == anomaly_id]
    if a.empty:
        raise KeyError(f"unknown anomaly_id {anomaly_id}")
    a = a.iloc[0]
    flagged = list(a["detectors"])
    units, X, fitted, train, names = _ctx(dataset)
    stored = json.loads((out / "explanations.json").read_text()).get(anomaly_id)
    if stored:
        ex, source = stored, "Stored by the pipeline (top 30 alerts)"
    else:
        name = next((n for n in MODELS if n in flagged and n in fitted), None)
        if not name:          # flagged only by rule/statistical detectors: there is no model score to explain
            return {"anomaly_id": anomaly_id, "detectors": flagged, "shap": [], "counterfactual": None,
                    "why_none": f"flagged by {', '.join(flagged)} only (rule and statistical detectors); "
                                f"SHAP explains model detectors ({' or '.join(n for n in MODELS if n in fitted) or 'none on this system'})"}
        det = fitted[name]
        i = units.index[units["unit_id"] == a["unit_id"]][0]
        sh = _shap_top(det, X.loc[[i]])[0]
        feat = sh[0]["feature"]
        med = float(X.loc[train, feat].median())
        ex = {"detector": name, "shap": sh, "counterfactual": _counterfactual(det, X.loc[[i]], feat, med)}
        source = "Computed now with the frozen detector"
    cf = ex["counterfactual"]
    return {"anomaly_id": anomaly_id, "detector": ex["detector"], "detectors": flagged, "source": source,
            "shap": [{**s, "label": label(s["feature"], names)} for s in ex["shap"]],
            "counterfactual": {**cf, "label": label(cf["feature"], names)}}
