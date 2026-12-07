"""Determinism check: run detection twice and diff the outputs. Must be 0."""
from __future__ import annotations

import hashlib
import json

import pandas as pd

from logpulse.common import config
from logpulse.detect.run import run_detection


def _fingerprint(dataset: str) -> tuple[str, set]:
    an = pd.read_parquet(config.processed_dir(dataset) / "anomalies.parquet")
    rows = an[["anomaly_id", "score", "severity"]].astype(str).agg("|".join, axis=1)
    return hashlib.sha1("\n".join(sorted(rows)).encode()).hexdigest(), set(rows)


def rerun_diff(dataset: str, log=print) -> dict:
    thr = config.artifacts_dir(dataset) / "thresholds.json"
    dets = list(json.loads(thr.read_text())) if thr.exists() else None    # same detectors as the last (agent) run
    h0, r0 = _fingerprint(dataset) if (config.processed_dir(dataset) / "anomalies.parquet").exists() else ("", set())
    run_detection(dataset, dets, log=lambda *_: None)
    h1, r1 = _fingerprint(dataset)
    run_detection(dataset, dets, log=lambda *_: None)
    h2, r2 = _fingerprint(dataset)
    diff = len(r1 ^ r2) + (len(r0 ^ r2) if h0 else 0)
    same = h1 == h2 and (not h0 or h0 == h2)
    log(f"[{dataset}] rerun diff vs the agent run and a second rerun: {diff} rows differ")
    return {"dataset": dataset, "rows_differ": diff, "identical": same, "hash": h2}
