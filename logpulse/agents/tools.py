"""Shared helpers for agents: run trace (JSONL) and masking before text goes to a hosted LLM."""
from __future__ import annotations

import json
import re
from datetime import datetime

from logpulse.common import config

_IP = re.compile(r"(?<![\w.])\d{1,3}(?:\.\d{1,3}){3}(?::\d+)?(?![\w.])")
_HOST = re.compile(r"\b[\w-]+(?:\.[\w-]+)*\.(?:com|net|org|edu|gov|io|local|lan|hk|cn|uk|de|in)\b", re.IGNORECASE)


def mask_for_llm(text: str) -> str:
    """Hard rule 8: hide IPs and hostnames before any text leaves the laptop."""
    return _HOST.sub("<HOST>", _IP.sub("<IP>", text))


def trace(run_id: str, node: str, event: str, dataset: str | None = None, **detail) -> None:
    config.RUNS_DIR.mkdir(parents=True, exist_ok=True)
    rec = {"ts": datetime.now().isoformat(timespec="seconds"), "run_id": run_id, "node": node,
           "dataset": dataset, "event": event, **detail}
    with open(config.RUNS_DIR / f"{run_id}.jsonl", "a", encoding="utf-8") as f:
        f.write(json.dumps(rec, default=str) + "\n")
