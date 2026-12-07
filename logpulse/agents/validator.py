"""Code gate check: every number written in agent text must exist in the facts the tools produced.
(Hard rule 1: the LLM never produces a number.)"""
from __future__ import annotations

import re

NUM = re.compile(r"(?<![\w.])-?\d[\d,]*(?:\.\d+)?%?")
IGNORE = {"0", "1", "2", "3", "4", "5"}          # small counting words ("top 5", "2 detectors") are not claims


def fact_numbers(obj, out: set | None = None) -> set:
    out = set() if out is None else out
    if isinstance(obj, bool):
        return out
    if isinstance(obj, (int, float)):
        out.add(float(obj))
    elif isinstance(obj, str):
        for m in NUM.findall(obj):
            out.add(float(m.rstrip("%").replace(",", "")))
    elif isinstance(obj, dict):
        for v in obj.values():
            fact_numbers(v, out)
    elif isinstance(obj, (list, tuple)):
        for v in obj:
            fact_numbers(v, out)
    return out


def _matches(token: str, facts: set) -> bool:
    pct = token.endswith("%")
    raw = token.rstrip("%").replace(",", "")
    x = float(raw)
    tol = 0.5 * 10 ** -(len(raw.split(".")[1]) if "." in raw else 0)
    cands = [x] + ([x / 100] if pct else [])
    for f in facts:
        for c in cands:
            t = tol / 100 if (pct and c is not x) else tol
            if abs(f - c) <= t + 1e-9:
                return True
    return False


def check_numbers(text: str, facts: dict) -> list[str]:
    """Numbers in `text` that are not in `facts` (empty list = passes)."""
    known = fact_numbers(facts)
    bad = []
    for tok in NUM.findall(text):
        if tok.rstrip("%") in IGNORE:
            continue
        if not _matches(tok, known):
            bad.append(tok)
    return bad


def check_claims(text: str, cmp: dict) -> list[str]:
    """Words must match the facts too: a reason may not claim new event types or errors that the
    baseline comparison (compare_to_baseline output) says are 0. Empty list = passes."""
    low, bad = text.lower(), []
    if "new event" in low and cmp.get("new_event_types", 1) == 0 and "no new event" not in low \
            and "0 new event" not in low:
        bad.append("claims new event types, facts have 0")
    if "error" in low and cmp.get("error_lines", 1) == 0 and "no error" not in low and "0 error" not in low:
        bad.append("claims errors, facts have 0 error lines")
    return bad
