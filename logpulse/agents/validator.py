"""Code gate check: every number written in agent text must exist in the facts the tools produced.
(Hard rule 1: the LLM never produces a number.)"""
from __future__ import annotations

import re
from functools import lru_cache
from pathlib import Path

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


# Identifiers and times are checked as whole strings: an alert id, IP or time that is not in the facts is blocked
# even when its digits happen to appear somewhere in the facts (check_numbers alone would let "10.250.99.1" pass
# because "10.250" is a known number).
TOKENS = {
    "alert id": re.compile(r"\bA-[0-9a-f]{16}\b"),
    "evidence id": re.compile(r"\bE-[0-9a-f]{16}\b"),
    "action id": re.compile(r"\b[A-Z]{2,5}-\d{1,2}\b"),
    "block id": re.compile(r"\bblk_-?\d+\b"),
    "IP": re.compile(r"(?<![\d.])\d{1,3}(?:\.\d{1,3}){3}(?![\d.])"),
    "date": re.compile(r"\b\d{4}-\d{2}-\d{2}\b"),
    "time": re.compile(r"(?<![\d:])\d{2}:\d{2}(?::\d{2})?(?![\d:])"),
}


def fact_text(obj) -> str:
    """Every string and number in the facts, one per line (for whole-token lookups)."""
    if isinstance(obj, dict):
        return "\n".join(f"{k}\n{fact_text(v)}" for k, v in obj.items())
    if isinstance(obj, (list, tuple, set)):
        return "\n".join(fact_text(v) for v in obj)
    return str(obj)


@lru_cache(maxsize=1)
def action_prefixes() -> frozenset:
    """Action ids are runbook ids (SSH-2, HW-1): only these prefixes count, so "UTF-8" is not an action id."""
    rb = Path(__file__).resolve().parents[2] / "knowledge" / "runbooks"
    return frozenset(m.split("-")[0] for f in rb.glob("*.md") for m in TOKENS["action id"].findall(f.read_text(encoding="utf-8")))


def check_ids(text: str, facts) -> list[str]:
    """Ids, IPs, dates and times in `text` that do not appear in `facts` (empty list = passes)."""
    blob = fact_text(facts)
    return [f"{kind} {tok}" for kind, rx in TOKENS.items() for tok in rx.findall(text)
            if tok not in blob and (kind != "action id" or tok.split("-")[0] in action_prefixes())]


def check_facts(text: str, facts) -> list[str]:
    """The code gate: numbers, ids, IPs, dates and times in agent text must all come from the facts."""
    return check_numbers(text, facts) + check_ids(text, facts)
