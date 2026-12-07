"""Runbook search (BM25, no extra dependency) + operator feedback memory + append-only decision log.

search_runbooks(query, dataset)  -> top runbooks with scores; abstains when the best score is weak
signal_matches(runbook, texts)   -> which of the runbook's signals appear in the incident's event names/texts
confidence(score, matches)       -> High / Medium / Low, computed by code (never by the LLM)
record_decision(...)             -> appends to runs/decisions.jsonl (who approved/rejected what, when, why)
recall_feedback(dataset, events) -> earlier decisions on similar incidents (Jaccard of event-type sets)
"""
from __future__ import annotations

import json
import math
import re
from collections import Counter
from datetime import datetime
from pathlib import Path

from logpulse.common.config import REPO_ROOT as ROOT

RUNBOOK_DIR = ROOT / "knowledge" / "runbooks"
DECISIONS = ROOT / "runs" / "decisions.jsonl"
MIN_SCORE = 5.0           # below this best score the Advisor abstains (no runbook fits)
SIMILAR = 0.5             # Jaccard of event-type sets for "same kind of incident"
K1, B = 1.5, 0.75


def _tok(text: str) -> list[str]:
    return re.findall(r"[a-z0-9_]+", text.lower())


def load_runbooks() -> list[dict]:
    books = []
    for p in sorted(RUNBOOK_DIR.glob("*.md")):
        if p.name.lower() == "readme.md":
            continue
        text = p.read_text(encoding="utf-8")
        head = re.search(r"^# (\S+): (.+)$", text, re.M)
        ds = re.search(r"^datasets:\s*(.+)$", text, re.M)
        sig = re.search(r"^signals:\s*(.+)$", text, re.M)
        actions = []
        for m in re.finditer(r"^- (\S+) \| (.+?) \| impact: (.+?) \| risk: (.+)$", text, re.M):
            actions.append({"action_id": m.group(1), "action": m.group(2).strip(),
                            "impact": m.group(3).strip(), "risk": m.group(4).strip()})
        notes = text.split("## Confidence notes")[-1].strip() if "## Confidence notes" in text else ""
        books.append({"runbook_id": head.group(1), "title": head.group(2).strip(), "file": p.name,
                      "datasets": [d.strip() for d in ds.group(1).split(",")] if ds else ["any"],
                      "signals": [s.strip().lower() for s in sig.group(1).split(",")] if sig else [],
                      "actions": actions, "notes": notes,
                      "tokens": _tok(head.group(2) + " " + (sig.group(1) + " ") * 2 + " ".join(a["action"] for a in actions))})
    return books


def search_runbooks(query: str, dataset: str, k: int = 3) -> dict:
    every = load_runbooks()                    # IDF over all runbooks, then keep this dataset's
    books = [b for b in every if dataset in b["datasets"] or "any" in b["datasets"]]
    if not books:
        return {"query": query, "results": [], "abstain": True, "why": f"no runbooks for {dataset}"}
    avg = sum(len(b["tokens"]) for b in every) / len(every)
    df = Counter(t for b in every for t in set(b["tokens"]))
    q = _tok(query)
    scored = []
    for b in books:
        tf, s = Counter(b["tokens"]), 0.0
        for t in q:
            if t not in tf:
                continue
            idf = math.log(1 + (len(every) - df[t] + 0.5) / (df[t] + 0.5))
            s += idf * tf[t] * (K1 + 1) / (tf[t] + K1 * (1 - B + B * len(b["tokens"]) / avg))
        scored.append((round(s, 2), b))
    scored.sort(key=lambda x: -x[0])
    res = [{"runbook_id": b["runbook_id"], "title": b["title"], "score": s, "file": b["file"],
            "actions": b["actions"], "signals": b["signals"], "notes": b["notes"]} for s, b in scored[:k] if s > 0]
    best = res[0]["score"] if res else 0.0
    return {"query": query, "results": res, "abstain": best < MIN_SCORE,
            "why": f"best score {best} {'<' if best < MIN_SCORE else '>='} {MIN_SCORE}"}


def signal_matches(runbook: dict, texts: list[str]) -> list[str]:
    blob = " ".join(texts).lower()
    blob_tokens = set(_tok(blob))
    hits = []
    for s in runbook["signals"]:
        words = _tok(s)
        if s in blob or (len(words) > 1 and all(w in blob_tokens for w in words)):
            hits.append(s)
    return hits


def confidence(score: float, matches: int) -> str:
    if score >= 2 * MIN_SCORE and matches >= 2:
        return "High"
    if score >= MIN_SCORE and matches >= 1:
        return "Medium"
    return "Low"


def record_decision(dataset: str, incident_id: str, event_ids: list[str], action: dict, decision: str,
                    note: str = "", by: str = "operator") -> dict:
    row = {"at": datetime.now().isoformat(timespec="seconds"), "dataset": dataset, "incident": incident_id,
           "event_ids": sorted(set(event_ids)), "runbook_id": action.get("runbook_id"), "action_id": action.get("action_id"),
           "action": action.get("action"), "decision": decision, "note": note, "by": by}
    DECISIONS.parent.mkdir(parents=True, exist_ok=True)
    with open(DECISIONS, "a", encoding="utf-8") as fh:        # append-only
        fh.write(json.dumps(row) + "\n")
    return row


def recall_feedback(dataset: str, event_ids: list[str]) -> list[dict]:
    if not DECISIONS.exists():
        return []
    mine, out = set(event_ids), []
    for line in DECISIONS.read_text(encoding="utf-8").splitlines():
        try:
            r = json.loads(line)
        except json.JSONDecodeError:
            continue
        theirs = set(r.get("event_ids", []))
        if r.get("dataset") != dataset or not theirs or not mine:
            continue
        sim = len(mine & theirs) / len(mine | theirs)
        if sim >= SIMILAR:
            out.append({**r, "similarity": round(sim, 2)})
    return out[-20:]
