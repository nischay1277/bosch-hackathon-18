import duckdb, pandas as pd, numpy as np, lightgbm as lgb, sys
from sklearn.metrics import average_precision_score, f1_score, precision_score, recall_score
SLOT = sys.argv[1] if len(sys.argv) > 1 else "10 minutes"
con = duckdb.connect(); ev = 'data/processed/bgl/events/*.parquet'
long = con.execute(f"select time_bucket(interval '{SLOT}', ts) slot, template_id, count(*) c, sum(label) a, sum(case when level in ('ERROR','FATAL','FAILURE','SEVERE') then 1 else 0 end) e from read_parquet('{ev}') group by 1,2").df()
slots = long.groupby("slot").agg(n=("c", "sum"), a=("a", "sum"), e=("e", "sum")).sort_index()
q = long[long.a == 0]
top = q.groupby("template_id").c.sum().sort_values(ascending=False).index[:200]
X = q[q.template_id.isin(top)].pivot_table(index="slot", columns="template_id", values="c", fill_value=0).reindex(slots.index, fill_value=0)
X.columns = [f"T{c}" for c in X.columns]
X = np.log1p(X)
R = X.rolling(6, min_periods=1).sum().shift(1).fillna(0).add_prefix("prev1h_")
F = pd.concat([X, R], axis=1)
t = (slots.index - slots.index[0]).total_seconds() / 60
F["log_n"] = np.log1p(slots.n.values); F["err_share"] = (slots.e / slots.n).values
alert = (slots.a > 0).values
last = pd.Series(np.where(alert, t, np.nan)).shift(1).ffill().values
F["min_since_alert"] = np.nan_to_num(t - last, nan=1e6)
F["min_since_prev_slot"] = np.r_[1e6, np.diff(t)]
quiet = ~alert
cum = np.r_[0, np.cumsum(alert)]
step = pd.Timedelta(SLOT).total_seconds() / 60
n = len(slots); cut1, cut2 = int(n * .6), int(n * .8)
split = np.array(["train"] * cut1 + ["val"] * (cut2 - cut1) + ["test"] * (n - cut2))
for H in [30, 60, 120, 240]:
    lo = np.searchsorted(t, t + step); hi = np.searchsorted(t, t + step + H)
    y = (cum[hi] - cum[lo]) > 0
    tr, va, te = quiet & (split == "train"), quiet & (split == "val"), quiet & (split == "test")
    m = lgb.LGBMClassifier(n_estimators=300, learning_rate=0.03, num_leaves=15, min_child_samples=20, colsample_bytree=0.5, subsample=0.8, subsample_freq=1, random_state=42, verbose=-1).fit(F[tr], y[tr])
    pv, pt = m.predict_proba(F[va])[:, 1], m.predict_proba(F[te])[:, 1]
    ths = np.unique(np.quantile(pv, np.linspace(.5, .995, 100))); th = max(ths, key=lambda h: f1_score(y[va], pv >= h))
    rec = F["min_since_alert"].values <= 360
    print(f"{SLOT} H={H}: rows tr/va/te {tr.sum()}/{va.sum()}/{te.sum()} pos {y[tr].sum()}/{y[va].sum()}/{y[te].sum()} | val PR-AUC {average_precision_score(y[va], pv):.3f} base {y[va].mean():.3f} | test PR-AUC {average_precision_score(y[te], pt):.3f} base {y[te].mean():.3f} P {precision_score(y[te], pt>=th, zero_division=0):.3f} R {recall_score(y[te], pt>=th):.3f} F1 {f1_score(y[te], pt>=th):.3f} | recency6h F1 {f1_score(y[te], rec[te]):.3f} P {precision_score(y[te], rec[te]):.3f} R {recall_score(y[te], rec[te]):.3f}")
