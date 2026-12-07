import numpy as np, pandas as pd, lightgbm as lgb
from sklearn.metrics import average_precision_score, f1_score, precision_score, recall_score
from logpulse.detect.predict import _frame
df, cols = _frame("bgl")
t = df["t"].to_numpy(); lab = df["label"].to_numpy(); grp = df["group"].to_numpy()
prev_lab = df.groupby("group")["label"].shift(1).fillna(0).to_numpy()
prev_gap = (df["t"] - df.groupby("group")["t"].shift(1)).fillna(1e9).to_numpy()
onset = (lab == 1) & ((prev_lab == 0) | (prev_gap > 30))
# target A: same midplane alerts again within next 60 min ; target B: other midplanes start alerting within 60 min after this window
yA = np.zeros(len(df), bool)
for g, idx in df.groupby("group").indices.items():
    tt = t[idx]; c = np.r_[0, np.cumsum(lab[idx])]
    lo = np.searchsorted(tt, tt + 30); hi = np.searchsorted(tt, tt + 90)
    yA[idx] = (c[hi] - c[lo]) > 0
# B: count onsets on other groups in (t+30, t+90]
on_t = np.sort(t[onset]); 
cnt = np.searchsorted(on_t, t + 90, side="right") - np.searchsorted(on_t, t + 30, side="right")
yB = cnt >= 3
split = df["split"].to_numpy()
for name, y in [("persists 60min", yA), ("3+ other midplanes start within 60min", yB)]:
    tr, va, te = onset & (split == "train"), onset & (split == "val"), onset & (split == "test")
    m = lgb.LGBMClassifier(n_estimators=300, learning_rate=0.05, num_leaves=31, colsample_bytree=0.5, subsample=0.8, subsample_freq=1, random_state=42, verbose=-1).fit(df.loc[tr, cols], y[tr])
    pv, pt = m.predict_proba(df.loc[va, cols])[:, 1], m.predict_proba(df.loc[te, cols])[:, 1]
    ths = np.unique(np.quantile(pv, np.linspace(.05, .995, 120))); th = max(ths, key=lambda h: f1_score(y[va], pv >= h))
    rule = (df["midplanes_alerting_now"].to_numpy() >= 1)
    print(f"{name}: n {tr.sum()}/{va.sum()}/{te.sum()} pos-rate {y[tr].mean():.2f}/{y[va].mean():.2f}/{y[te].mean():.2f} | test PR-AUC {average_precision_score(y[te], pt):.3f} P {precision_score(y[te], pt>=th):.3f} R {recall_score(y[te], pt>=th):.3f} F1 {f1_score(y[te], pt>=th):.3f} | rule(others alerting now) F1 {f1_score(y[te], rule[te]):.3f} | always-yes F1 {f1_score(y[te], np.ones(te.sum(),bool)):.3f}")
