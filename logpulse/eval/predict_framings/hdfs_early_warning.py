import duckdb, numpy as np, pandas as pd, lightgbm as lgb
from sklearn.metrics import average_precision_score, f1_score, precision_score, recall_score
con = duckdb.connect(); ev = 'data/processed/hdfs/events/*.parquet'
units = pd.read_parquet('data/processed/hdfs/units.parquet', columns=['unit_id', 'end', 'label', 'split', 'n_lines']).set_index('unit_id')
for K in [3, 5, 10]:
    long = con.execute(f"""with r as (select session_id, template_id, ts, row_number() over (partition by session_id order by ts, line_no) rn from read_parquet('{ev}') where session_id is not null)
      select session_id, template_id, count(*) c, max(ts) tk from r where rn <= {K} group by 1, 2""").df()
    X = long.pivot_table(index='session_id', columns='template_id', values='c', fill_value=0)
    X.columns = [f'T{c}' for c in X.columns]
    tk = long.groupby('session_id').tk.max()
    u = units.loc[units.index.intersection(X.index)]
    X = X.loc[u.index]; y = u.label.to_numpy().astype(int); sp = u.split.to_numpy()
    full = (u.n_lines.to_numpy() <= K)   # sessions already complete at K events
    m = lgb.LGBMClassifier(n_estimators=200, learning_rate=0.05, num_leaves=31, random_state=42, verbose=-1).fit(X[sp == 'train'], y[sp == 'train'])
    pv, pt = m.predict_proba(X[sp == 'val'])[:, 1], m.predict_proba(X[sp == 'test'])[:, 1]
    ths = np.unique(np.quantile(pv, np.linspace(.5, .9995, 200))); th = max(ths, key=lambda h: f1_score(y[sp == 'val'], pv >= h))
    yt = y[sp == 'test']; pr = pt >= th
    lead = (u.end - tk.loc[u.index]).dt.total_seconds().to_numpy()[sp == 'test'] / 60
    hit = pr & (yt == 1)
    print(f"K={K}: test P {precision_score(yt, pr):.3f} R {recall_score(yt, pr):.3f} F1 {f1_score(yt, pr):.3f} PR-AUC {average_precision_score(yt, pt):.3f} | caught anomalies {hit.sum()}/{yt.sum()} | lead to session end median {np.median(lead[hit]):.1f} min p25 {np.percentile(lead[hit],25):.1f} | share of caught already complete {full[sp=='test'][hit].mean():.2f}")
