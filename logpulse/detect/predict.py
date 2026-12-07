"""Prediction tool: risk that an incident starts in the next H minutes, with honest checks.

What we tested on BGL / HDFS before choosing this design (numbers in docs/PROJECT-CONTEXT.md §9,
scripts in logpulse/eval/predict_framings/):
  * per-midplane "quiet window -> alert soon": test PR-AUC 0.03 (base 0.005); most alert windows have no
    quiet window before them on that midplane, so there is nothing to predict from
  * single precursor event types ("when X appears an alert follows"): no rule kept its lift on the test period
  * HDFS early warning from the first K events: failing blocks finish within seconds, so no lead time
  * system-wide alerts DO cluster in time -> this tool.

Labelled (BGL): one row = one 10-minute system slot with no alert. Target = an alert within H minutes after it.
Two candidate models, picked on validation by PR-AUC:
  recency table  P(alert within H | time since the last alert), counted on train   (explainable)
  LightGBM       template counts of this slot and the hour before + recency features
Risk bands from validation: High = probability >= the max-F1 threshold, Medium = above the base rate, else Low.
Unlabelled: "unsupervised risk" = trend of the detector score; no labels, so it is NOT validated (always marked).

Run: python -m logpulse.detect.predict --dataset bgl
"""
from __future__ import annotations

import argparse
import json
import pickle

import duckdb
import lightgbm as lgb
import numpy as np
import pandas as pd
from sklearn.metrics import average_precision_score, f1_score, precision_score, recall_score

from logpulse.common.config import SEED, artifacts_dir, processed_dir

SLOT_MIN = 10
HORIZONS = [60, 240]                              # minutes after the slot closes
RECENCY_BINS = [0, 30, 60, 180, 360, 1440, 1e12]  # minutes since the last alert
LABELLED = {"bgl"}


def _slots(dataset: str) -> pd.DataFrame:
    ev = (processed_dir(dataset) / "events" / "*.parquet").as_posix()
    q = f"""SELECT time_bucket(INTERVAL '{SLOT_MIN} minutes', ts) AS slot, template_id, count(*) AS c,
                   sum(coalesce(label, 0)) AS a FROM read_parquet('{ev}') GROUP BY 1, 2"""
    return duckdb.connect().execute(q).df()


def _frame(dataset: str):
    long = _slots(dataset)
    slots = long.groupby("slot").agg(n=("c", "sum"), a=("a", "sum")).sort_index()
    quiet_lines = long[long["a"] == 0]
    top = quiet_lines.groupby("template_id")["c"].sum().sort_values(ascending=False).index[:200]
    X = (quiet_lines[quiet_lines["template_id"].isin(top)]
         .pivot_table(index="slot", columns="template_id", values="c", fill_value=0)
         .reindex(slots.index, fill_value=0))
    X.columns = [f"T{c}" for c in X.columns]
    X = np.log1p(X)
    F = pd.concat([X, X.rolling(6, min_periods=1).sum().shift(1).fillna(0).add_prefix("hour_before_")], axis=1)
    t = (slots.index - slots.index[0]).total_seconds().to_numpy() / 60
    alert = (slots["a"] > 0).to_numpy()
    last = pd.Series(np.where(alert, t, np.nan)).shift(1).ffill().to_numpy()
    F["minutes_since_alert"] = np.nan_to_num(t - last, nan=1e7)
    F["alert_slots_last_6h"] = pd.Series(alert.astype(int), index=slots.index).rolling("6h").sum().shift(1).fillna(0).to_numpy()
    F["log_lines"] = np.log1p(slots["n"].to_numpy())
    n = len(t)
    split = np.array(["train"] * int(n * .6) + ["val"] * (int(n * .8) - int(n * .6)) + ["test"] * (n - int(n * .8)))
    return slots, F, t, alert, split


def _target(t, alert, horizon):
    cum = np.r_[0, np.cumsum(alert)]
    lo, hi = np.searchsorted(t, t + SLOT_MIN), np.searchsorted(t, t + SLOT_MIN + horizon)
    return (cum[hi] - cum[lo]) > 0


def _scores(y, prob, th):
    pred = prob >= th
    return {"pr_auc": round(float(average_precision_score(y, prob)), 4), "base_rate": round(float(y.mean()), 4),
            "precision_high": round(float(precision_score(y, pred, zero_division=0)), 4),
            "recall_high": round(float(recall_score(y, pred, zero_division=0)), 4),
            "f1_high": round(float(f1_score(y, pred, zero_division=0)), 4)}


def _best_threshold(y, prob):
    cands = np.unique(np.quantile(prob, np.linspace(0.3, 0.995, 150)))
    return float(max(cands, key=lambda th: f1_score(y, prob >= th, zero_division=0)))


def _lead(t, alert, split, warn, horizon, part="test"):
    """Alert onsets (no alert in the hour before) and how long before them the first High warning came."""
    onsets = [i for i in range(1, len(t)) if split[i] == part and alert[i]
              and not alert[np.searchsorted(t, t[i] - 60):i].any()]
    leads = []
    for i in onsets:
        j = np.searchsorted(t, t[i] - SLOT_MIN - horizon)
        w = [k for k in range(j, i) if warn[k]]
        if w:
            leads.append(t[i] - (t[w[0]] + SLOT_MIN))
    return {"onsets": len(onsets), "warned_before": len(leads),
            "onset_recall": round(len(leads) / len(onsets), 4) if onsets else None,
            "lead_minutes_median": round(float(np.median(leads)), 1) if leads else None}


def train_risk(dataset: str = "bgl", log=print) -> dict:
    if dataset not in LABELLED:
        return unsupervised_risk(dataset, log)
    slots, F, t, alert, split = _frame(dataset)
    quiet = ~alert
    tr, va, te = (quiet & (split == s) for s in ("train", "val", "test"))
    out = {"dataset": dataset, "kind": "supervised (labelled alerts)", "slot_minutes": SLOT_MIN,
           "question": "no alert in this 10-minute slot; will an alert start within H minutes?",
           "rows": {"train": int(tr.sum()), "val": int(va.sum()), "test": int(te.sum())}, "horizons": {}}
    keep = {}
    rec_bin = np.digitize(F["minutes_since_alert"].to_numpy(), RECENCY_BINS) - 1
    for h in HORIZONS:
        y = _target(t, alert, h)
        table = {int(k): float(y[tr][rec_bin[tr] == k].mean()) for k in np.unique(rec_bin[tr])}
        p_rec = np.array([table.get(int(k), float(y[tr].mean())) for k in rec_bin])
        m = lgb.LGBMClassifier(n_estimators=300, learning_rate=0.03, num_leaves=15, colsample_bytree=0.5,
                               subsample=0.8, subsample_freq=1, random_state=SEED, verbose=-1).fit(F[tr], y[tr])
        p_lgb = m.predict_proba(F)[:, 1]
        cand = {"recency table": p_rec, "LightGBM": p_lgb}
        val_auc = {k: float(average_precision_score(y[va], p[va])) for k, p in cand.items()}
        best = max(val_auc, key=val_auc.get)
        other = [k for k in cand if k != best][0]
        p = cand[best]
        th = _best_threshold(y[va], p[va])
        res = {"chosen": best, "val_pr_auc": {k: round(v, 4) for k, v in val_auc.items()},
               "high_threshold": round(th, 4), "medium_threshold": round(float(y[va].mean()), 4),
               "test": _scores(y[te], p[te], th),
               "test_other_model": {"model": other, **_scores(y[te], cand[other][te], _best_threshold(y[va], cand[other][va]))},
               "lead_time_test": _lead(t, alert, split, (p >= th) & quiet, h),
               "recency_table": {f"{RECENCY_BINS[k]:.0f}-{RECENCY_BINS[k + 1]:.0f} min": round(v, 4) for k, v in table.items()}}
        out["horizons"][str(h)] = res
        keep[h] = (best, m, table, p, th, y)
        log(f"[predict] {dataset} H={h}: chose {best} (val PR-AUC {res['val_pr_auc']}) | test {res['test']} "
            f"| other {res['test_other_model']} | lead {res['lead_time_test']}")
    h = HORIZONS[0]
    best, m, table, p, th, y = keep[h]
    out["default_horizon_min"] = h
    med = out["horizons"][str(h)]["medium_threshold"]
    risk = pd.DataFrame({"slot": slots.index, "split": split, "alert_now": alert, "risk": p,
                         "band": np.where(p >= th, "High", np.where(p >= med, "Medium", "Low")),
                         "alert_within_h": y, "minutes_since_alert": F["minutes_since_alert"].to_numpy(), "horizon_min": h})
    risk.loc[risk["alert_now"], "band"] = "Incident now"
    risk.to_parquet(processed_dir(dataset) / "risk.parquet", index=False)
    with open(artifacts_dir(dataset) / "predictor.pkl", "wb") as fh:
        pickle.dump({"model": best, "lgbm": m, "recency_table": table, "threshold": th, "horizon": h}, fh)
    (artifacts_dir(dataset) / "predictor.json").write_text(json.dumps(out, indent=2))
    return out


def unsupervised_risk(dataset: str, log=print) -> dict:
    """No labels: risk = recent detector score relative to the training period. Not validated."""
    sc = pd.read_parquet(processed_dir(dataset) / "detector_scores.parquet")
    units = pd.read_parquet(processed_dir(dataset) / "units.parquet", columns=["unit_id", "start", "end"])
    df = units.merge(sc, on="unit_id").sort_values("start").reset_index(drop=True)
    score_cols = [c for c in sc.columns if c.endswith("_score")]
    train = df[df["split"] == "train"]
    # each detector score -> percentile within its training distribution, then the max over detectors
    pct = np.column_stack([np.searchsorted(np.sort(train[c].to_numpy()), df[c].to_numpy()) / max(len(train), 1)
                           for c in score_cols]).max(axis=1)
    df["score_pct"] = pct
    df["risk"] = pd.Series(pct).ewm(span=6).mean().to_numpy()          # smooth over the last ~6 windows
    df["trend"] = df["risk"].diff(3).fillna(0)
    val = df.loc[df["split"] == "val", "risk"]
    hi, me = float(val.quantile(0.95)), float(val.quantile(0.8))
    df["band"] = np.where(df["risk"] >= hi, "High", np.where(df["risk"] >= me, "Medium", "Low"))
    df[["unit_id", "start", "end", "split", "score_pct", "risk", "trend", "band"]].to_parquet(
        processed_dir(dataset) / "risk.parquet", index=False)
    out = {"dataset": dataset, "kind": "unsupervised risk (no labels, NOT validated)",
           "how": "max detector-score percentile vs training, smoothed over ~6 windows; bands = validation quantiles 0.8 / 0.95",
           "detectors": score_cols, "high_threshold": round(hi, 4), "medium_threshold": round(me, 4),
           "latest": {"start": str(df["start"].iloc[-1]), "risk": round(float(df["risk"].iloc[-1]), 4), "band": str(df["band"].iloc[-1])}}
    (artifacts_dir(dataset) / "predictor.json").write_text(json.dumps(out, indent=2))
    log(f"[predict] {dataset}: {out['kind']} | latest {out['latest']}")
    return out


def risk_now(dataset: str, at=None) -> dict:
    """Read tool for agents: the risk band at (or just before) a time, plus how it was measured."""
    rp, pj = processed_dir(dataset) / "risk.parquet", artifacts_dir(dataset) / "predictor.json"
    if not rp.exists() or not pj.exists():
        return {"dataset": dataset, "available": False, "reason": "risk not computed: run python -m logpulse.detect.predict"}
    r, meta = pd.read_parquet(rp), json.loads(pj.read_text())
    tcol = "slot" if "slot" in r.columns else "start"
    sub = r if at is None else r[r[tcol] <= pd.Timestamp(at)]
    if sub.empty:
        return {"dataset": dataset, "available": False, "reason": f"no risk row at or before {at}"}
    row = sub.iloc[-1]
    res = {"dataset": dataset, "available": True, "kind": meta["kind"], "at": str(row[tcol]),
           "risk": round(float(row["risk"]), 4), "band": str(row["band"])}
    if dataset in LABELLED:
        h = meta["horizons"][str(meta["default_horizon_min"])]
        res.update({"horizon_min": meta["default_horizon_min"], "model": h["chosen"],
                    "test_precision_high": h["test"]["precision_high"], "test_recall_high": h["test"]["recall_high"],
                    "test_base_rate": h["test"]["base_rate"], "minutes_since_alert": round(float(row["minutes_since_alert"]), 1)})
    return res


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--dataset", default="bgl")
    ap.add_argument("--all", action="store_true", help="every dataset except hdfs (sessions have no time-to-failure)")
    a = ap.parse_args()
    for d in (["bgl", "openssh", "proxifier", "healthapp", "windows"] if a.all else [a.dataset]):
        train_risk(d)
