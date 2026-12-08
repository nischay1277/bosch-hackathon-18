"""Pick one demo alert per system for the presentation: a serious alert where the Correlation agent keeps at least one link,
preferring a forecast that came true for an event that is rare otherwise (low base rate). Real data only.

Run:  python -m logpulse.eval.demo_examples        -> docs/demo_examples.json (the React Overview page reads it)
"""
from __future__ import annotations

import json
import time
from pathlib import Path

import pandas as pd

from logpulse.agents import team
from logpulse.common import config
from logpulse.ui.theme import NAME, plain_reason
from logpulse.xai.causal import next_appearance
from logpulse.xai.timeline import scope_of

OUT = Path(__file__).resolve().parents[2] / "docs" / "demo_examples.json"
ORDER = ["openssh", "bgl", "hdfs", "proxifier", "healthapp", "windows"]
DEMO = {"openssh": "A-bd751967d5c3e51c"}            # the rehearsed alert stays the OpenSSH example


def candidates(ds: str, n: int = 10) -> list:
    an = pd.read_parquet(config.processed_dir(ds) / "anomalies.parquet", columns=["anomaly_id", "start", "severity", "reason"])
    hi = an[an["severity"] == "High"].sort_values("start")
    pick = hi.iloc[::max(1, len(hi) // n)].head(n)
    rows = list(pick.itertuples())
    if ds in DEMO:
        rows = [r for r in hi.itertuples() if r.anomaly_id == DEMO[ds]]
    return rows


def judge(ds: str, r) -> dict | None:
    tl, out = team._timeline(ds, r.anomaly_id), team._links(ds, r.anomaly_id)
    chain = out["chain"]
    if not chain:
        return None
    where, label = scope_of(ds, tl["anomaly"]["unit_id"])
    names = {e["event_id"] for e in tl["events"]}
    checks = []
    for l in [l for l in chain if l["cause"] in names][:3]:
        if ds == "hdfs":
            break
        within = min(60, int(l["lag_min"] or 1) + 10)
        x = next_appearance(ds, l["effect"], tl["anomaly"]["end"], within, where)
        checks.append({"watch": l["effect_name"], "after": l["cause_name"], "within_min": within,
                       "appeared": x["appeared"], "first_at": x["first_at"], "base_rate": x["base_rate"]})
    came = [c for c in checks if c["appeared"]]
    best = min(came, key=lambda c: c["base_rate"] if c["base_rate"] is not None else 1) if came else None
    l0 = chain[0]
    return {"system": ds, "name": NAME[ds][0], "sub": NAME[ds][1], "anomaly_id": r.anomaly_id, "start": str(r.start)[:16],
            "plain": plain_reason(r.reason), "scope": label, "links_kept": len(chain), "links_rejected": len(out["rejected_links"]),
            "link": f"{l0['cause_name']} precedes and predicts {l0['effect_name']}: {l0['lag_min']} min later, "
                    f"{l0['lift']}x more often than chance (p {'< 0.001' if l0['p_value'] < 0.001 else '= ' + str(round(l0['p_value'], 3))})",
            "forecast": best, "forecasts_checked": len(checks), "forecasts_came_true": len(came),
            "score": (len(came) > 0, -(best["base_rate"] if best and best["base_rate"] is not None else 1), len(chain))}


def main():
    out = {}
    for ds in ORDER:
        t0, found = time.perf_counter(), []
        for r in candidates(ds):
            try:
                j = judge(ds, r)
            except Exception as e:                       # one bad alert must not stop the pick
                print(f"  {ds} {r.anomaly_id}: {type(e).__name__} {e}")
                continue
            if j:
                found.append(j)
        if found:
            best = max(found, key=lambda j: j["score"])
            best.pop("score")
            best["tried"] = len(candidates(ds))
            out[ds] = best
            print(f"{ds}: {best['anomaly_id']} {best['link']} | forecast {best['forecast']} ({time.perf_counter() - t0:.0f} s)")
        else:
            print(f"{ds}: no alert with a kept link among {len(candidates(ds))} tried")
    OUT.write_text(json.dumps({"made_by": "python -m logpulse.eval.demo_examples", "made_at": time.strftime("%Y-%m-%d %H:%M"),
                               "examples": out}, indent=1), encoding="utf-8")
    print("wrote", OUT)


if __name__ == "__main__":
    main()
