"""Does the incident-response graph work, and does the LLM add anything over its rules path?

For each dataset: N High anomalies from the test period (evenly spaced in time). Each runs through the graph twice,
rules-only and with the LLM, stopping at the human-approval pause (no decisions written).
Measured per run:
  correlation  links proposed / accepted by the Critic
  prediction   watch-list hit rate: did each watched event appear within its window after the incident?
               compared with its base rate (how often it appears in any window of that length in the 72 h before)
  critic       how many agent outputs the Critic corrected
  advisor      actions proposed, abstentions
Run: python -m logpulse.eval.incident_eval --n 6
"""
from __future__ import annotations

import argparse
import json
import time

import numpy as np
import pandas as pd
from dotenv import load_dotenv

from logpulse.common import config
from logpulse.xai.causal import next_appearance

DATASETS = ["openssh", "proxifier", "healthapp", "windows", "bgl", "hdfs"]


def pick(ds: str, n: int) -> list[str]:
    a = pd.read_parquet(config.processed_dir(ds) / "anomalies.parquet", columns=["anomaly_id", "unit_id", "start", "severity"])
    u = pd.read_parquet(config.processed_dir(ds) / "units.parquet", columns=["unit_id", "split"])
    a = a.merge(u, on="unit_id")
    pool = a[(a["split"] == "test") & (a["severity"] == "High")]
    if len(pool) < n:
        pool = a[(a["split"] == "test") & (a["severity"].isin(["High", "Medium"]))]
    pool = pool.sort_values("start")
    idx = np.unique(np.linspace(0, len(pool) - 1, min(n, len(pool))).astype(int))
    return pool.iloc[idx]["anomaly_id"].tolist()


def measure(ds: str, st: dict, seconds: float) -> dict:
    steps = {s["name"] + ("" if s["name"] != "Critic" else f"#{i}"): s for i, s in enumerate(st["steps"])}
    corr = next(s for s in st["steps"] if s["name"] == "Correlation agent")
    proposed = sum(len(r["pairs"]) for r in corr["detail"]["rounds"])
    hits, base = [], []
    if ds != "hdfs":
        for w in st.get("watch", []):
            r = next_appearance(ds, w["event_id"], st["timeline"]["anomaly"]["end"], int(w["within_min"]), st["where"])
            hits.append(r["appeared"])
            base.append(r["base_rate"] if r["base_rate"] is not None else np.nan)
    critic_fixes = sum(len(s["detail"].get("notes", [])) for s in st["steps"] if s["name"] == "Critic")
    return {"seconds": round(seconds, 1), "by": [s["by"] for s in st["steps"] if s["kind"] == "agent" and s["name"] != "Critic"],
            "links_proposed": proposed, "links_accepted": len(st.get("chain", [])),
            "links_rejected": len(st.get("rejected_links", [])), "rounds": len(corr["detail"]["rounds"]),
            "watch": len(st.get("watch", [])), "watch_hits": int(sum(hits)), "watch_base": float(np.nansum(base)),
            "escalate": st.get("escalate"), "route": st.get("route"), "critic_fixes": critic_fixes,
            "proposals": len(st.get("proposals", [])), "abstained": st.get("route") == "advise" and not st.get("proposals"),
            "withheld": len(st.get("withheld", []))}


def summarise(rows: list[dict]) -> dict:
    d = pd.DataFrame(rows)
    w = d[d["watch"] > 0]
    return {"incidents": len(d), "median_seconds": float(d["seconds"].median()),
            "links_proposed": int(d["links_proposed"].sum()), "links_accepted": int(d["links_accepted"].sum()),
            "acceptance": round(float(d["links_accepted"].sum() / max(d["links_proposed"].sum(), 1)), 3),
            "incidents_with_chain": int((d["links_accepted"] > 0).sum()),
            "watch_items": int(w["watch"].sum()), "watch_hit_rate": round(float(w["watch_hits"].sum() / max(w["watch"].sum(), 1)), 3),
            "watch_base_rate": round(float(w["watch_base"].sum() / max(w["watch"].sum(), 1)), 3),
            "critic_fixes": int(d["critic_fixes"].sum()), "escalated": int(d["escalate"].fillna(False).sum()),
            "advisor_runs": int((d["route"] == "advise").sum()), "abstained": int(d["abstained"].sum()),
            "llm_steps_fell_back": int(sum(b.count("rules") for b in d["by"]))}


def main(n: int, datasets: list[str]):
    load_dotenv(config.REPO_ROOT / ".env")
    from logpulse.agents import incident
    from logpulse.agents.incident import start_incident
    incident.RUN_INDEX = config.RUNS_DIR / "eval_threads.jsonl"       # eval runs stay out of the dashboard's activity feed
    from logpulse.agents.llm import model_name
    out = {"model": model_name("reasoning"), "n_per_dataset": n, "datasets": {}}
    for ds in datasets:
        res = {"rules": [], "llm": []}
        for aid in pick(ds, n):
            for mode in ("rules", "llm"):
                t0 = time.perf_counter()
                _, st, _ = start_incident(ds, aid, use_llm=(mode == "llm"))
                m = measure(ds, st, time.perf_counter() - t0)
                res[mode].append({"anomaly_id": aid, **m})
                print(f"{ds} {aid} {mode}: links {m['links_accepted']}/{m['links_proposed']} watch {m['watch_hits']}/{m['watch']} "
                      f"(base {m['watch_base']:.2f}) critic {m['critic_fixes']} route {m['route']} props {m['proposals']} {m['seconds']}s", flush=True)
        out["datasets"][ds] = {mode: summarise(r) for mode, r in res.items() if r}
        out["datasets"][ds]["runs"] = res
        print(ds, json.dumps({k: v for k, v in out["datasets"][ds].items() if k != "runs"}), flush=True)
    slug = out["model"].replace("ollama:", "").replace(":", "-").replace("/", "-")
    (config.ARTIFACTS_DIR / f"incident_eval_{slug}.json").write_text(json.dumps(out, indent=2, default=str))
    return out


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--n", type=int, default=6)
    ap.add_argument("--datasets", nargs="*", default=DATASETS)
    a = ap.parse_args()
    main(a.n, a.datasets)
