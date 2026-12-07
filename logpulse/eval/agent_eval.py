"""Does the Log Analysis agent add value? Triage of flagged TEST anomalies on a labelled dataset.

For a random sample of flagged test units: facts = compare_to_baseline + the SHAP explanation; the agent proposes
confirm / downgrade / escalate; the Critic checks it (one retry with its feedback). Labels are used only to score.
Compared with: keep every alert (no triage) and the rules verdict. A downgrade = the alert is dropped.

    python -m logpulse.eval.agent_eval --dataset bgl --n 60 [--model ollama:qwen2.5:7b]
"""
from __future__ import annotations

import argparse
import json
import os
import time

import pandas as pd

from logpulse.agents.investigator import Verdict, check_proposal, compare_to_baseline, get_explanation, rule_verdict
from logpulse.agents.llm import get_llm, model_name
from logpulse.agents.tools import mask_for_llm
from logpulse.common import config

PROMPT = ("You are the Log Analysis agent triaging one alert from the {ds} system. Decide: confirm (a real problem), "
          "downgrade (a false alarm: error lines near expected_error_lines, no new event types, no important event "
          "missing), or escalate (worse than its severity). Reason: one sentence, only numbers from the facts.\n"
          "Facts: {facts}")


def agent_triage(llm, ds: str, aid: str) -> tuple[str, str, int]:
    cmp = compare_to_baseline(ds, aid)
    facts = mask_for_llm(json.dumps({**cmp, "explanation": get_explanation(ds, aid)}, default=str))[:3500]
    feedback = ""
    for attempt in (1, 2):
        v = llm.with_structured_output(Verdict).invoke(PROMPT.format(ds=ds, facts=facts) + feedback)
        verdict = v.verdict.strip().lower()
        ok, why = check_proposal(cmp, verdict)
        if ok and verdict in ("confirm", "downgrade", "escalate"):
            return verdict, v.reason, attempt
        feedback = f"\nThe Critic rejected '{verdict}': {why}. Decide again."
    return "confirm", "the Critic rejected twice, so the alert is kept", 2


def scores(lab: pd.Series, kept: pd.Series) -> dict:
    tp = int((kept & lab.eq(1)).sum())
    return {"alerts_kept": int(kept.sum()), "precision": round(tp / max(int(kept.sum()), 1), 4),
            "true_anomalies_kept": f"{tp} of {int(lab.eq(1).sum())}",
            "false_alarms_removed": f"{int((~kept & lab.eq(0)).sum())} of {int(lab.eq(0).sum())}"}


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--dataset", default="bgl")
    ap.add_argument("--n", type=int, default=60)
    ap.add_argument("--model", default=None)
    args = ap.parse_args()
    if args.model:
        os.environ["LLM_MODEL"] = args.model
    ds, llm = args.dataset, get_llm()
    out = config.processed_dir(ds)
    an = pd.read_parquet(out / "anomalies.parquet", columns=["anomaly_id", "unit_id", "severity"])
    units = pd.read_parquet(out / "units.parquet", columns=["unit_id", "split", "label"])
    an = an.merge(units, on="unit_id")
    an = an[an["split"].eq("test") & an["label"].notna()].sample(n=args.n, random_state=config.SEED)
    rows, t0 = [], time.perf_counter()
    for _, r in an.iterrows():
        rv = rule_verdict(compare_to_baseline(ds, r["anomaly_id"]))[0]
        try:
            av, why, tries = agent_triage(llm, ds, r["anomaly_id"]) if llm is not None else (rv, "rules", 0)
        except Exception as e:                       # timeout / bad output: keep the alert (safe side)
            av, why, tries = "confirm", f"LLM failed: {str(e)[:80]}", 0
        rows.append({"anomaly_id": r["anomaly_id"], "severity": r["severity"], "label": int(r["label"]),
                     "rules": rv, "agent": av, "agent_reason": why, "tries": tries})
    df = pd.DataFrame(rows)
    res = {"dataset": ds, "model": model_name() if llm is not None else "rules", "n": len(df),
           "seconds": round(time.perf_counter() - t0, 1),
           "no_triage": scores(df["label"], pd.Series(True, index=df.index)),
           "rules": scores(df["label"], df["rules"].ne("downgrade")),
           "agent": scores(df["label"], df["agent"].ne("downgrade")),
           "agent_downgrades": int(df["agent"].eq("downgrade").sum()),
           "critic_retries": int(df["tries"].eq(2).sum()), "rows": rows}
    slug = res["model"].replace(":", "_").replace("/", "_")
    (config.artifacts_dir(ds) / f"agent_eval_{slug}.json").write_text(json.dumps(res, indent=2))
    print(json.dumps({k: v for k, v in res.items() if k != "rows"}, indent=1))


if __name__ == "__main__":
    main()
