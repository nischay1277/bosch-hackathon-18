import duckdb, numpy as np, pandas as pd, sys
ds = sys.argv[1]; SLOT = "10 minutes"; H = int(sys.argv[2]) if len(sys.argv) > 2 else 60
con = duckdb.connect(); ev = f'data/processed/{ds}/events/*.parquet'
long = con.execute(f"select time_bucket(interval '{SLOT}', ts) slot, template_id, count(*) c, sum(coalesce(label,0)) a from read_parquet('{ev}') group by 1,2").df()
slots = long.groupby("slot").a.sum().sort_index()
alert = (slots > 0).to_numpy(); s_index = slots.index
t = (s_index - s_index[0]).total_seconds().to_numpy() / 60
n = len(t); cut1, cut2 = int(n * .6), int(n * .8)
cum = np.r_[0, np.cumsum(alert)]
lo = np.searchsorted(t, t + 10); hi = np.searchsorted(t, t + 10 + H)
y = (cum[hi] - cum[lo]) > 0          # alert in the next H after this slot closes
nxt_alert_t = np.array([t[lo[i]:hi[i]][alert[lo[i]:hi[i]]][0] if y[i] else np.nan for i in range(n)])
pos = {s: i for i, s in enumerate(s_index)}
q = long[long.a == 0].copy(); q["i"] = q.slot.map(pos)
quiet = ~alert
rows = []
for tid, g in q.groupby("template_id"):
    idx = g.i.to_numpy(); idx = idx[quiet[idx]]
    tr = idx[idx < cut1]; va = idx[(idx >= cut1) & (idx < cut2)]; te = idx[idx >= cut2]
    if len(tr) < 20: continue
    rows.append((tid, len(tr), y[tr].mean(), len(va), y[va].mean() if len(va) else np.nan, len(te), y[te].mean() if len(te) else np.nan,
                 np.nanmedian(nxt_alert_t[te][y[te]] - t[te][y[te]] - 10) if len(te) and y[te].any() else np.nan))
r = pd.DataFrame(rows, columns=["tid", "n_tr", "p_tr", "n_va", "p_va", "n_te", "p_te", "lead_te"])
base = [y[:cut1][quiet[:cut1]].mean(), y[cut1:cut2][quiet[cut1:cut2]].mean(), y[cut2:][quiet[cut2:]].mean()]
print(ds, "H", H, "base rates tr/va/te", np.round(base, 3))
r["lift_tr"] = r.p_tr / base[0]
print(r.sort_values("lift_tr", ascending=False).head(8).round(3).to_string())
sel = r[(r.lift_tr >= 1.5) & (r.n_va >= 5) & (r.p_va >= 1.5 * base[1])]   # rule kept only if it also holds on validation
print("rules kept", len(sel)); print(sel.sort_values("p_va", ascending=False).head(12).round(3).to_string())
te_mask = np.zeros(n, bool); 
for tid in sel.tid: 
    idx = q[q.template_id == tid].i.to_numpy(); te_mask[idx[idx >= cut2]] = True
te_mask &= quiet
P = y[te_mask].mean() if te_mask.any() else 0
onset_te = [i for i in range(cut2, n) if alert[i] and not alert[i-1]]
caught = sum(te_mask[max(cut2, np.searchsorted(t, t[i] - H - 10)):i].any() for i in onset_te)
print(f"combined on test: warnings {te_mask.sum()} precision {P:.3f} (base {base[2]:.3f}) | alert onsets warned before {caught}/{len(onset_te)}")
