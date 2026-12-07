"""Detectors. Each one learns "normal" from the train units only, gets a threshold that is then frozen,
and scores every unit. score > threshold = flag.

D1 new event type     - templates never seen in training appear in the unit
D2 count distance     - the mix of event types differs from the training mix (cosine distance)
D3 robust spike       - error or volume count far above the training median (robust z-score on log counts,
                        limit = max(3.5, 99.5th percentile of training z) so heavy-tailed logs do not flag 30% of units)
D5 isolation forest   - unusual combination of event mix + rates (scikit-learn IsolationForest)
LGBM supervised       - LightGBM trained on train labels, threshold picked on validation (HDFS, BGL only)
"""
from __future__ import annotations

import numpy as np
import pandas as pd
from sklearn.ensemble import IsolationForest
from sklearn.metrics import f1_score

from logpulse.common.config import SEED

TRAIN_QUANTILE = 0.995      # unsupervised thresholds: 99.5th percentile of training scores
Z_LIMIT = 3.5               # robust z-score limit for D3


def _robust_scale(x: pd.Series) -> tuple[float, float]:
    med = float(x.median())
    mad = float((x - med).abs().median()) * 1.4826
    if mad == 0:
        mad = float((x - med).abs().mean()) * 1.2533 or 1.0   # many zero windows: fall back to mean deviation
    return med, mad


class D1NewEvent:
    name, needs_labels = "D1", False
    description = "Event types never seen in the training period appear (count of new templates)."

    def fit(self, X, y=None, X_val=None, y_val=None):
        # 0 for most logs; for logs that keep producing new message types (BGL) the limit is the 99.5th
        # percentile on the validation units (after the template freeze, before test), then frozen
        self.threshold = 0.0 if X_val is None else float(np.quantile(X_val["new_templates"], TRAIN_QUANTILE))
        return self

    def score(self, X):
        return X["new_templates"].astype(float)


class D2CountDistance:
    name, needs_labels = "D2", False
    description = "The mix of event types in the unit is far from the training mix (cosine distance)."

    def fit(self, X, y=None, X_val=None, y_val=None):
        self.cols = [c for c in X.columns if c.startswith("p_")]
        self.center = X[self.cols].mean().to_numpy()
        self.threshold = float(np.quantile(self.score(X), TRAIN_QUANTILE))
        return self

    def score(self, X):
        P = X[self.cols].to_numpy(dtype=float)
        num = P @ self.center
        den = np.linalg.norm(P, axis=1) * np.linalg.norm(self.center) + 1e-12
        return pd.Series(1 - num / den, index=X.index)


class D3Spike:
    name, needs_labels = "D3", False
    description = "Error lines or total lines far above the training median (robust z-score of log counts)."

    def fit(self, X, y=None, X_val=None, y_val=None):
        self.err = _robust_scale(np.log1p(X["n_error"]))
        self.vol = _robust_scale(np.log1p(X["n_lines"]))
        self.threshold = max(Z_LIMIT, float(np.quantile(self.score(X), TRAIN_QUANTILE)))
        return self

    def z(self, X) -> pd.DataFrame:
        return pd.DataFrame({"z_error": (np.log1p(X["n_error"]) - self.err[0]) / self.err[1],
                             "z_lines": (np.log1p(X["n_lines"]) - self.vol[0]) / self.vol[1]}, index=X.index)

    def score(self, X):
        return self.z(X).max(axis=1)


class D5IsolationForest:
    name, needs_labels = "D5", False
    description = "Unusual combination of event mix and rates (IsolationForest, explained with SHAP)."

    def fit(self, X, y=None, X_val=None, y_val=None):
        self.cols = [c for c in X.columns if c.startswith(("p_", "c_"))] + ["log_lines", "error_rate", "warn_rate"]
        train = X[self.cols]
        if len(train) > 100_000:
            train = train.sample(100_000, random_state=SEED)
        self.model = IsolationForest(n_estimators=200, random_state=SEED, n_jobs=1).fit(train.to_numpy(dtype=np.float32))
        self.threshold = float(np.quantile(self.score(X), TRAIN_QUANTILE))
        return self

    def score(self, X):
        return pd.Series(-self.model.score_samples(X[self.cols].to_numpy(dtype=np.float32)), index=X.index)


class LGBMSupervised:
    name, needs_labels = "LGBM", True
    description = "LightGBM trained on the labelled training units; threshold picked on validation for best F1."

    def fit(self, X, y=None, X_val=None, y_val=None):
        from lightgbm import LGBMClassifier
        self.cols = [c for c in X.columns if c.startswith(("p_", "c_"))] + ["log_lines", "error_rate", "warn_rate", "new_templates"]
        self.model = LGBMClassifier(n_estimators=200, learning_rate=0.05, num_leaves=31, class_weight="balanced",
                                    random_state=SEED, deterministic=True, force_row_wise=True, n_jobs=1, verbose=-1)
        self.model.fit(X[self.cols].to_numpy(dtype=np.float32), y.astype(int))
        val_scores = self.score(X_val)
        grid = np.unique(np.concatenate([[0.5], np.quantile(val_scores, np.linspace(0.5, 0.999, 120))]))
        f1s = [f1_score(y_val.astype(int), (val_scores > t).astype(int), zero_division=0) for t in grid]
        self.threshold = float(grid[int(np.argmax(f1s))]) if len(grid) else 0.5
        self.val_f1 = float(max(f1s)) if f1s else 0.0
        return self

    def score(self, X):
        return pd.Series(self.model.predict_proba(X[self.cols].to_numpy(dtype=np.float32))[:, 1], index=X.index)


REGISTRY = {d.name: d for d in (D1NewEvent, D2CountDistance, D3Spike, D5IsolationForest, LGBMSupervised)}
NEVER_CUT = ("D1", "D2", "D3")
