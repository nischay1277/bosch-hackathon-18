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
    description = ("The mix of event types is far from EVERY training unit's mix (cosine distance to the nearest "
                   "of up to 5,000 sampled training units).")
    SAMPLE, CHUNK = 5000, 4000

    def fit(self, X, y=None, X_val=None, y_val=None):
        self.cols = [c for c in X.columns if c.startswith("p_")]
        P = self._norm(X)
        idx = np.random.default_rng(SEED).choice(len(P), size=min(self.SAMPLE, len(P)), replace=False)
        self.S = P[idx]
        own = np.full(len(P), -1)
        own[idx] = np.arange(len(idx))           # leave-one-out: a sampled unit may not match itself
        self.threshold = float(np.quantile(self._nn(P, own), TRAIN_QUANTILE))
        return self

    def _norm(self, X):
        P = X[self.cols].to_numpy(dtype=np.float32)
        n = np.linalg.norm(P, axis=1, keepdims=True)
        n[n == 0] = 1.0
        return P / n

    def _nn(self, P, own=None):
        out = np.empty(len(P), dtype=np.float32)
        for a in range(0, len(P), self.CHUNK):
            sim = P[a:a + self.CHUNK] @ self.S.T
            if own is not None:
                j = own[a:a + self.CHUNK]
                r = np.nonzero(j >= 0)[0]
                sim[r, j[r]] = -1.0
            out[a:a + self.CHUNK] = 1.0 - sim.max(axis=1)
        return out

    def score(self, X):
        if not hasattr(self, "S"):             # bundle saved by the older version (distance to the mean mix)
            P = X[self.cols].to_numpy(dtype=float)
            num = P @ self.center
            den = np.linalg.norm(P, axis=1) * np.linalg.norm(self.center) + 1e-12
            return pd.Series(1 - num / den, index=X.index)
        return pd.Series(self._nn(self._norm(X)), index=X.index)


class D3Spike:
    name, needs_labels = "D3", False
    description = ("Error lines, total lines or the error RATE far above the training median "
                   "(robust z-scores; each limit = max(3.5, training 99.5th percentile)).")

    def fit(self, X, y=None, X_val=None, y_val=None):
        self.err = _robust_scale(np.log1p(X["n_error"]))
        self.vol = _robust_scale(np.log1p(X["n_lines"]))
        z = self.z(X)
        self.threshold = max(Z_LIMIT, float(np.quantile(z[["z_error", "z_lines"]].max(axis=1), TRAIN_QUANTILE)))
        rate = X["n_error"] / X["n_lines"].clip(lower=1)
        self.rate = _robust_scale(rate)
        self.rate_limit = max(Z_LIMIT, float(np.quantile((rate - self.rate[0]) / self.rate[1], TRAIN_QUANTILE)))
        return self

    def z(self, X) -> pd.DataFrame:
        out = pd.DataFrame({"z_error": (np.log1p(X["n_error"]) - self.err[0]) / self.err[1],
                            "z_lines": (np.log1p(X["n_lines"]) - self.vol[0]) / self.vol[1]}, index=X.index)
        if hasattr(self, "rate"):
            out["z_rate"] = (X["n_error"] / X["n_lines"].clip(lower=1) - self.rate[0]) / self.rate[1]
        return out

    def score(self, X):
        z = self.z(X)
        s = z[["z_error", "z_lines"]].max(axis=1)
        if "z_rate" in z:                        # rescaled so 'score > threshold' <=> z_rate > its own limit
            s = np.maximum(s, z["z_rate"] * self.threshold / self.rate_limit)
        return s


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
