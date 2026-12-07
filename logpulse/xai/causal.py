"""Lagged-link tool: does event type A precede and predict event type B?

Wording rule: a link means "A precedes and predicts B" in this history. Never "causes" or "proves".

lagged_link(dataset, cause, effect, until, where) on 1-minute counts over the `history_hours` before `until`:
  * Granger F-test (statsmodels): do past A counts improve the forecast of B beyond B's own past? min p over lags 1..max_lag
  * follow rate: P(B within L minutes after a minute with A) vs P(B within L minutes after any minute) -> lift
  significant = p < 0.01 and lift >= 1.5 and enough data (A and B each in >= 5 minutes)
next_appearance(dataset, event, after, minutes, where): did B appear in the next minutes, and how often does it
appear in any window of that length (base rate) -> used to check the Prediction agent's watch list.
"""
from __future__ import annotations

import warnings

import duckdb
import numpy as np
import pandas as pd

from logpulse.common.config import processed_dir

P_MAX, LIFT_MIN, MIN_SLOTS = 0.01, 1.5, 5


def _series(dataset: str, tids: list[int], lo, hi, where: str) -> pd.DataFrame:
    ev = (processed_dir(dataset) / "events" / "*.parquet").as_posix()
    ids = ",".join(str(int(t)) for t in tids)
    df = duckdb.connect().execute(f"""SELECT time_bucket(INTERVAL '1 minute', ts) AS m, template_id, count(*) AS c
        FROM read_parquet('{ev}') WHERE ts >= TIMESTAMP '{lo}' AND ts < TIMESTAMP '{hi}' AND template_id IN ({ids})
        AND {where} GROUP BY 1, 2""").df()
    idx = pd.date_range(pd.Timestamp(lo).floor("min"), pd.Timestamp(hi).floor("min"), freq="1min")
    wide = df.pivot_table(index="m", columns="template_id", values="c", fill_value=0).reindex(idx, fill_value=0)
    for t in tids:
        if int(t) not in wide.columns:
            wide[int(t)] = 0
    return wide


def _tid(event_id: str) -> int:
    return int(str(event_id).lstrip("T"))


def lagged_link(dataset: str, cause: str, effect: str, until, where: str = "TRUE",
                history_hours: int = 168, max_lag: int = 10) -> dict:
    a, b = _tid(cause), _tid(effect)
    until = pd.Timestamp(until)
    lo = until - pd.Timedelta(hours=history_hours)
    out = {"cause": cause, "effect": effect, "history": f"{history_hours} h before {until}", "max_lag_min": max_lag,
           "method": "Granger F-test on 1-minute counts + follow-rate lift"}
    if a == b:
        return {**out, "significant": False, "why": "cause and effect are the same event type"}
    w = _series(dataset, [a, b], lo, until, where)
    xa, xb = (w[a].to_numpy() > 0), (w[b].to_numpy() > 0)
    out["scope"] = "incident location" if where != "TRUE" else "whole system"
    if (xa.sum() < MIN_SLOTS or xb.sum() < MIN_SLOTS) and where != "TRUE":   # too rare here: use the whole system
        w = _series(dataset, [a, b], lo, until, "TRUE")
        xa, xb = (w[a].to_numpy() > 0), (w[b].to_numpy() > 0)
        out["scope"] = "whole system (too few minutes at the incident location)"
    out.update({"cause_minutes": int(xa.sum()), "effect_minutes": int(xb.sum())})
    if xa.sum() < MIN_SLOTS or xb.sum() < MIN_SLOTS:
        return {**out, "significant": False, "why": f"not enough history (each needs >= {MIN_SLOTS} minutes with the event)"}
    # follow rate: B within 1..L minutes after A, vs after any minute
    nb = np.convolve(xb[::-1].astype(int), np.ones(max_lag, int), "full")[:len(xb)][::-1]   # B in [t, t+L-1]
    b_next = np.r_[nb[1:], 0] > 0                                                          # B in [t+1, t+L]
    follow, base = float(b_next[xa].mean()), float(b_next.mean())
    lift = follow / base if base > 0 else 0.0
    p, lag = 1.0, None
    try:
        from statsmodels.tsa.stattools import grangercausalitytests
        y = np.column_stack([np.log1p(w[b].to_numpy()), np.log1p(w[a].to_numpy())])
        with warnings.catch_warnings():
            warnings.simplefilter("ignore")
            res = grangercausalitytests(y, maxlag=max_lag)
        pv = {k: float(v[0]["ssr_ftest"][1]) for k, v in res.items()}
        lag = int(min(pv, key=pv.get))
        p = pv[lag]
    except Exception as e:                      # constant series etc.: no test, not significant
        out["test_error"] = str(e)[:80]
    sig = bool(p < P_MAX and lift >= LIFT_MIN)
    return {**out, "p_value": float(f"{p:.3g}"), "lag_min": lag, "follow_rate": round(follow, 3),
            "base_rate": round(base, 3), "lift": round(lift, 2), "significant": sig,
            "why": ("precedes and predicts" if sig else f"not significant (needs p < {P_MAX} and lift >= {LIFT_MIN})")}


def next_appearance(dataset: str, event_id: str, after, minutes: int, where: str = "TRUE", history_hours: int = 72) -> dict:
    t = _tid(event_id)
    after = pd.Timestamp(after)
    w = _series(dataset, [t], after - pd.Timedelta(hours=history_hours), after + pd.Timedelta(minutes=minutes), where)
    x = w[t].to_numpy() > 0
    n_hist = history_hours * 60
    hist, fut = x[:n_hist], x[n_hist:n_hist + minutes]
    windows = np.convolve(hist.astype(int), np.ones(minutes, int), "valid") > 0
    first = w.index[n_hist:n_hist + minutes][fut]
    return {"event_id": event_id, "after": str(after), "minutes": minutes, "appeared": bool(fut.any()),
            "first_at": str(first[0]) if len(first) else None, "minutes_with_event": int(fut.sum()),
            "base_rate": round(float(windows.mean()), 3) if len(windows) else None}
