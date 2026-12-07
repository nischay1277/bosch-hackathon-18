"""Stable IDs: the same inputs always give the same ID, so a rerun diffs to zero."""
from __future__ import annotations

import hashlib


def stable_id(*parts: object, length: int = 16) -> str:
    text = "|".join(str(p) for p in parts)
    return hashlib.sha1(text.encode("utf-8")).hexdigest()[:length]


def anomaly_id(dataset: str, unit_id: str, start: object, end: object, detectors: list[str]) -> str:
    return "A-" + stable_id(dataset, unit_id, start, end, ",".join(sorted(detectors)))


def evidence_id(dataset: str, kind: str, ref: str) -> str:
    return "E-" + stable_id(dataset, kind, ref)
