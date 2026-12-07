"""Load a slice of one dataset into pandas for exploration (Milestone 1 notebook).

Same pieces as the pipeline: archive stream -> adapter (header split) -> Drain3 templates.
Writes nothing to disk. Duplicate lines are kept (bursts are signal) and every row keeps its raw line number.
"""
from __future__ import annotations

import re
import time
import zipfile
from dataclasses import dataclass, field

import pandas as pd

from logpulse.common import config
from logpulse.ingest.adapters import get_adapter
from logpulse.ingest.adapters.hdfs import BLOCK_ID
from logpulse.ingest.archive import LineReader
from logpulse.ingest.parser import TemplateParser

LEVEL_MAP = {
    "INFO": "INFO", "INFORMATION": "INFO", "NOTICE": "INFO",
    "WARN": "WARN", "WARNING": "WARN",
    "ERR": "ERROR", "ERROR": "ERROR", "SEVERE": "ERROR", "FAILURE": "ERROR",
    "FATAL": "FATAL", "CRITICAL": "FATAL", "DEBUG": "DEBUG",
}

# Keyword tags on template text. Order = priority for the single `category` column (first match wins).
CATEGORY_PATTERNS = {
    "error": r"\b(?:error|errors|fail(?:ed|ure|s)?|exception|fatal|panic|corrupt(?:ed)?|abort(?:ed)?)\b",
    "security": r"\b(?:password|auth\w*|invalid user|denied|refused|break-in|illegal)\b",
    "timeout": r"\b(?:timeout|timed out|expired)\b",
    "restart": r"\b(?:restart\w*|reboot\w*|shutdown|shutting down|starting|started|stopped|initializ\w*)\b",
    "warning": r"\bwarn(?:ing)?\b",
    "performance": r"\b(?:slow|latency|delay(?:ed)?|lifetime|bytes)\b",
}
_COMPILED = {k: re.compile(p, re.IGNORECASE) for k, p in CATEGORY_PATTERNS.items()}


@dataclass
class Slice:
    dataset: str
    events: pd.DataFrame
    templates: pd.DataFrame
    stats: dict
    examples: list = field(default_factory=list)       # (raw line, split fields) for the first lines
    block_labels: pd.Series | None = None              # HDFS only: block_id -> 0/1


def _fix_year_rollover(ts: pd.Series) -> pd.Series:
    """Yearless logs: a jump from Dec back to Jan means a new year."""
    rolled = (ts.dt.month.diff() < -6).cumsum()
    for k in range(1, int(rolled.max() or 0) + 1):
        mask = rolled == k
        ts[mask] = ts[mask] + pd.DateOffset(years=k)
    return ts


def tag_template(text: str) -> tuple[str, list[str]]:
    hits = [name for name, rx in _COMPILED.items() if rx.search(text)]
    return (hits[0] if hits else "other"), hits


def load_slice(dataset: str, max_lines: int | None = None) -> Slice:
    source = config.DATASETS[dataset]
    adapter = get_adapter(dataset)
    reader = LineReader(source, max_lines=max_lines)
    parser = TemplateParser()
    cache: dict[str, int] = {}          # raw message -> template id (repeats skip Drain3)
    rows, examples = [], []
    unparsed = continuation = 0

    t0 = time.perf_counter()
    for line_no, text in reader:
        f = adapter.split(text)
        if f is None:
            if dataset == "windows" and rows:
                continuation += 1       # no timestamp: belongs to the previous line
            else:
                unparsed += 1
            continue
        msg = f["message"]
        tid = cache.get(msg)
        if tid is None:
            tid = parser.learn(msg)
            cache[msg] = tid
        session = None
        if dataset == "hdfs":
            m = BLOCK_ID.search(msg)
            session = m.group(0) if m else None
        if len(examples) < 2:
            examples.append((text, f))
        rows.append((line_no, f["ts"], f.get("component"), f.get("level"), tid, f.get("label"), session, msg))
    seconds = time.perf_counter() - t0

    ev = pd.DataFrame(rows, columns=["line_no", "ts_raw", "component", "level", "template_id", "label_raw",
                                     "session_id", "message"])
    raw_ts = ev["ts_raw"] if adapter.assumed_year is None else f"{adapter.assumed_year} " + ev["ts_raw"]
    fmt = adapter.ts_format if adapter.assumed_year is None else "%Y " + adapter.ts_format
    ev["ts"] = pd.to_datetime(raw_ts, format=fmt, errors="coerce")
    if adapter.assumed_year is not None:
        ev["ts"] = _fix_year_rollover(ev["ts"])
    ev["level"] = ev["level"].str.upper().map(LEVEL_MAP).fillna(ev["level"].str.upper()).fillna("n/a")

    block_labels = None
    if dataset == "bgl":
        ev["label"] = (ev["label_raw"] != "-").astype(int)
        ev["alert_type"] = ev["label_raw"].where(ev["label_raw"] != "-")
    elif dataset == "hdfs":
        with zipfile.ZipFile(source.path) as zf, zf.open(config.HDFS_LABELS_MEMBER) as f:
            lab = pd.read_csv(f)
        block_labels = lab.set_index("BlockId")["Label"].eq("Anomaly").astype(int)
        ev["label"] = ev["session_id"].map(block_labels)
    else:
        ev["label"] = pd.NA
    ev = ev.drop(columns=["ts_raw", "label_raw"])

    # templates + keyword tags
    texts = {c.cluster_id: c.get_template() for c in parser.miner.drain.clusters}
    counts = ev["template_id"].value_counts()
    tpl = pd.DataFrame({"template_id": counts.index, "count": counts.values})
    tpl["text"] = tpl["template_id"].map(texts)
    tags = tpl["text"].map(tag_template)
    tpl["category"] = tags.str[0]
    tpl["tags"] = tags.str[1]
    cat_of = dict(zip(tpl["template_id"], tpl["category"]))
    ev["category"] = ev["template_id"].map(cat_of)
    ev["is_error"] = ev["level"].isin(["ERROR", "FATAL"]) | ev["category"].eq("error")
    ev["is_warn"] = ev["level"].eq("WARN") | ev["category"].eq("warning")

    n = reader.lines_read
    stats = {
        "lines_read": n,
        "parsed": len(ev),
        "header_split_pct": 100 * (len(ev) + continuation) / max(n, 1),
        "ts_parse_pct": 100 * ev["ts"].notna().mean() if len(ev) else 0.0,
        "unparsed": unparsed,
        "continuation": continuation,
        "templates": len(tpl),
        "seconds": seconds,
        "lines_per_sec": n / max(seconds, 1e-9),
        "truncated": reader.truncated,
        "slice": "full file" if (max_lines is None and source.max_lines is None) or n < (max_lines or 0)
                 else f"first {n:,} lines",
        "year_assumed": adapter.assumed_year,
    }
    return Slice(dataset, ev, tpl, stats, examples, block_labels)
