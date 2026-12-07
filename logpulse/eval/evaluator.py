"""Evaluation on the held-out test split.

Labelled (HDFS, BGL): precision, recall, F1, MCC, PR-AUC and false alarms per day, per detector and for the
ensemble (any severity, and High only). Thresholds were frozen on train/val, so test is never tuned on.
Unlabelled (Windows, HealthApp, OpenSSH, Proxifier): injected synthetic anomalies (eval/inject.py), marked synthetic.
Writes artifacts/<ds>/evaluation.json.
"""
from __future__ import annotations

import json

import numpy as np
import pandas as pd
from sklearn.metrics import average_precision_score, f1_score, matthews_corrcoef, precision_score, recall_score

from logpulse.common import config


def _metrics(y: np.ndarray, pred: np.ndarray, days: float, score: np.ndarray | None = None) -> dict:
    out = {"precision": precision_score(y, pred, zero_division=0), "recall": recall_score(y, pred, zero_division=0),
           "f1": f1_score(y, pred, zero_division=0), "mcc": matthews_corrcoef(y, pred) if len(set(pred)) > 1 else 0.0,
           "flagged": int(pred.sum()), "true_anomalies": int(y.sum()),
           "false_alarms_per_day": float(((pred == 1) & (y == 0)).sum() / max(days, 1e-9))}
    if score is not None and y.sum() > 0:
        out["pr_auc"] = average_precision_score(y, score)
    return {k: round(float(v), 4) if isinstance(v, float) else v for k, v in out.items()}


def evaluate_labelled(dataset: str) -> dict:
    out = config.processed_dir(dataset)
    s = pd.read_parquet(out / "detector_scores.parquet")
    units = pd.read_parquet(out / "units.parquet", columns=["unit_id", "start", "end"])
    t = s[s["split"] == "test"]
    tu = units.loc[t.index]
    days = (tu["end"].max() - tu["start"].min()).total_seconds() / 86400
    y = t["label"].fillna(0).astype(int).to_numpy()
    res = {"dataset": dataset, "kind": "labelled", "test_units": int(len(t)), "test_days": round(days, 2),
           "anomaly_ratio_test": round(float(y.mean()), 4), "detectors": {}}
    for c in [c for c in s.columns if c.endswith("_flag")]:
        name = c[:-5]
        res["detectors"][name] = _metrics(y, t[c].astype(int).to_numpy(), days, t[f"{name}_score"].to_numpy())
    res["ensemble_any"] = _metrics(y, t["severity"].notna().astype(int).to_numpy(), days, t["score"].fillna(0).to_numpy())
    res["ensemble_medium_up"] = _metrics(y, t["severity"].isin(["High", "Medium"]).astype(int).to_numpy(), days)
    res["ensemble_high"] = _metrics(y, t["severity"].eq("High").astype(int).to_numpy(), days)
    return res


def evaluate(dataset: str, log=print) -> dict:
    if config.DATASETS[dataset].labelled:
        res = evaluate_labelled(dataset)
        e = res["ensemble_any"]
        best = max(res["detectors"].items(), key=lambda kv: kv[1]["f1"])
        log(f"[{dataset}] test: ensemble P={e['precision']} R={e['recall']} F1={e['f1']} MCC={e['mcc']}; "
            f"best single {best[0]} F1={best[1]['f1']} MCC={best[1]['mcc']}")
    else:
        from logpulse.eval.inject import evaluate_injected
        res = evaluate_injected(dataset, log=log)
    (config.artifacts_dir(dataset) / "evaluation.json").write_text(json.dumps(res, indent=2))
    return res
