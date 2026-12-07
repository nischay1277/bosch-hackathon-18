"""Injected synthetic anomalies for unlabelled datasets (results are SYNTHETIC and marked as such).

We take test units, change their feature rows in a controlled way, and score them with the frozen detectors
(artifacts/<ds>/detectors.pkl). Four injection types, 50 units each (seed 42):
  error_burst   add error lines (an error event type seen in training) = 3x the unit's lines, min 20
  new_event     add 5 lines of an event type never seen in training
  volume_spike  multiply every count in the unit by 10
  mix_shift     move half of the unit's lines to the rarest event type seen in training
Detection rate = share of injected units the ensemble (any detector) flags. The false-positive rate is the
share of untouched test units that get flagged.
"""
from __future__ import annotations

import pickle

import numpy as np
import pandas as pd

from logpulse.common import config
from logpulse.detect.features import load_features

N_PER_TYPE = 50
TYPES = ("error_burst", "new_event", "volume_spike", "mix_shift")


def _counts(X: pd.DataFrame) -> pd.DataFrame:
    p = [c for c in X.columns if c.startswith("p_")]
    return X[p].mul(X["n_lines"], axis=0)


def _rebuild(C: pd.DataFrame, n_lines, n_error, new_t, n_warn_rate) -> pd.DataFrame:
    n = np.asarray(n_lines, dtype=np.float32)
    X = C.div(n, axis=0).astype(np.float32)
    X = pd.concat([X, np.log1p(C).rename(columns=lambda c: "c_" + c[2:]).astype(np.float32)], axis=1)
    X["log_lines"] = np.log1p(n)
    X["error_rate"] = np.asarray(n_error, dtype=np.float32) / n
    X["warn_rate"] = np.asarray(n_warn_rate, dtype=np.float32)
    X["new_templates"] = np.asarray(new_t, dtype=np.float32)
    X["n_error"] = np.asarray(n_error, dtype=np.float32)
    X["n_lines"] = n
    return X


def inject(X: pd.DataFrame, kind: str, error_col: str | None, rare_col: str) -> pd.DataFrame:
    C = _counts(X).copy()
    n, e, new_t = X["n_lines"].to_numpy().copy(), X["n_error"].to_numpy().copy(), X["new_templates"].to_numpy().copy()
    warn = X["warn_rate"].to_numpy() * n
    if kind == "error_burst":
        add = np.maximum(20, 3 * n)
        if error_col:
            C[error_col] += add
        n, e = n + add, e + add
    elif kind == "new_event":
        n, new_t = n + 5, new_t + 1
    elif kind == "volume_spike":
        C, n, e, warn = C * 10, n * 10, e * 10, warn * 10
    elif kind == "mix_shift":
        moved = C * 0.5
        C = C - moved
        C[rare_col] += moved.sum(axis=1)
    return _rebuild(C, n, e, new_t, warn / n)


def evaluate_injected(dataset: str, log=print) -> dict:
    units, X = load_features(dataset)
    with open(config.artifacts_dir(dataset) / "detectors.pkl", "rb") as f:
        fitted = pickle.load(f)
    templates = pd.read_parquet(config.processed_dir(dataset) / "templates.parquet")
    learned = set(c for c in X.columns if c.startswith("p_"))
    err_ids = templates[(templates["category"] == "error") & (templates["template_id"] < 100_000)]
    err_ids = err_ids.sort_values("count", ascending=False)["template_id"]
    error_col = next((f"p_T{t}" for t in err_ids if f"p_T{t}" in learned), None)
    train = units["split"].eq("train").to_numpy()
    shares = X.loc[train, sorted(learned)].mean()
    rare_col = shares[shares > 0].idxmin()

    def flags(Xs: pd.DataFrame) -> pd.DataFrame:
        f = pd.DataFrame({n: (d.score(Xs) > d.threshold).to_numpy() for n, d in fitted.items()}, index=Xs.index)
        f["ensemble"] = f.any(axis=1)
        return f

    test_idx = units.index[units["split"].eq("test")]
    base = flags(X.loc[test_idx])
    clean = base.index[~base["ensemble"]]                       # inject only into units that were normal
    rng = np.random.default_rng(config.SEED)
    pick = rng.choice(clean, size=min(N_PER_TYPE, len(clean)), replace=False) if len(clean) else []
    res = {"dataset": dataset, "kind": "synthetic_injection", "synthetic": True, "test_units": int(len(test_idx)),
           "false_positive_rate": round(float(base["ensemble"].mean()), 4),
           "false_positive_rate_by_detector": {k: round(float(v), 4) for k, v in base.drop(columns="ensemble").mean().items()},
           "error_template": error_col, "rare_template": rare_col, "injected_per_type": int(len(pick)), "types": {}}
    for kind in TYPES:
        if not len(pick):
            break
        f = flags(inject(X.loc[pick], kind, error_col, rare_col))
        res["types"][kind] = {k: round(float(v), 4) for k, v in f.mean().items()}
    rates = [v["ensemble"] for v in res["types"].values()]
    res["mean_detection_rate"] = round(float(np.mean(rates)), 4) if rates else None
    log(f"[{dataset}] SYNTHETIC injection: detection " + ", ".join(f"{k} {v['ensemble']:.0%}" for k, v in res["types"].items())
        + f"; false-positive rate on untouched test units {res['false_positive_rate']:.1%}")
    return res
