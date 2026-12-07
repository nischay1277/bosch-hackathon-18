"""Full-file parse: archive stream -> adapter -> Drain3 learn/freeze/match -> numbered Parquet parts.

Only this module writes events/templates Parquet (single-writer rule).
Chunk-level resume: after each part the Drain3 state and progress are saved; a rerun continues
from the last finished part instead of line 1. A finished dataset has a `_done` marker and is skipped.
"""
from __future__ import annotations

import json
import pickle
import shutil
import time
import zipfile
from collections import Counter

import pandas as pd

from logpulse.common import config
from logpulse.common.schema import EVENTS_COLUMNS, TEMPLATES_COLUMNS
from logpulse.ingest.adapters import Adapter, get_adapter
from logpulse.ingest.adapters.hdfs import BLOCK_ID
from logpulse.ingest.archive import LineReader
from logpulse.ingest.parser import NEW_TEMPLATE_OFFSET, TemplateParser
from logpulse.ingest.tags import normalise_level, tag_template


def paths(dataset: str):
    out = config.processed_dir(dataset)
    art = config.artifacts_dir(dataset)
    return out, out / "events", art, art / "parse_state.pkl", out / "_done"


def total_lines(dataset: str, max_lines: int | None = None) -> tuple[int, bool]:
    """Line count of the raw file (cached in the bundle). Needed to know where the train 60% ends."""
    art = config.artifacts_dir(dataset)
    art.mkdir(parents=True, exist_ok=True)
    f = art / "line_count.json"
    cached = json.loads(f.read_text()) if f.exists() else {}
    key = str(max_lines)
    if key not in cached:
        reader = LineReader(config.DATASETS[dataset], max_lines=max_lines)
        cached[key] = {"lines": reader.count(), "truncated": reader.truncated}
        f.write_text(json.dumps(cached))
    return cached[key]["lines"], cached[key]["truncated"]


def hdfs_block_labels() -> pd.Series:
    src = config.DATASETS["hdfs"]
    with zipfile.ZipFile(src.path) as zf, zf.open(config.HDFS_LABELS_MEMBER) as f:
        lab = pd.read_csv(f)
    return lab.set_index("BlockId")["Label"].eq("Anomaly").astype("int8")


def _to_ts(raw: pd.Series, adapter: Adapter, carry: dict) -> pd.Series:
    """Vectorised timestamp parse. Yearless logs: assume a year, and Dec -> Jan moves to the next year."""
    if adapter.assumed_year is None:
        return pd.to_datetime(raw, format=adapter.ts_format, errors="coerce")
    ts = pd.to_datetime(f"{adapter.assumed_year} " + raw, format="%Y " + adapter.ts_format, errors="coerce")
    month = ts.dt.month
    jumps = month.diff() < -6
    if carry.get("last_month") is not None and len(month) and month.iloc[0] - carry["last_month"] < -6:
        jumps.iloc[0] = True
    years = jumps.cumsum() + carry.get("years", 0)
    for k in sorted(set(years.unique()) - {0}):
        mask = years == k
        ts[mask] = ts[mask] + pd.DateOffset(years=int(k))
    valid = month.dropna()
    if len(valid):
        carry["last_month"] = int(valid.iloc[-1])
    carry["years"] = int(years.iloc[-1]) if len(years) else carry.get("years", 0)
    return ts


def _write_part(rows, dataset, adapter, st, labels, parts_dir) -> None:
    if not rows:
        return
    df = pd.DataFrame(rows, columns=["line_no", "ts_raw", "component", "level", "template_id", "session_id", "label_raw"])
    df["ts"] = _to_ts(df["ts_raw"].astype("string"), adapter, st["carry"])
    df["level"] = df["level"].map(normalise_level)
    if dataset == "bgl":
        df["label"] = (df["label_raw"] != "-").astype("Int8")
    elif dataset == "hdfs":
        df["label"] = df["session_id"].map(labels).astype("Int8")
    else:
        df["label"] = pd.array([pd.NA] * len(df), dtype="Int8")
    df["file"] = config.DATASETS[dataset].member
    df["template_id"] = df["template_id"].astype("int32")
    df = df[EVENTS_COLUMNS]
    final = parts_dir / f"part-{st['part']:05d}.parquet"
    tmp = final.with_suffix(".tmp")
    df.to_parquet(tmp, index=False)
    tmp.replace(final)
    st["part"] += 1


def _save_state(st, state_file) -> None:
    tmp = state_file.with_suffix(".tmp")
    with open(tmp, "wb") as f:
        pickle.dump(st, f)
    tmp.replace(state_file)


def parse_dataset(dataset: str, max_lines: int | None = None, adapter: Adapter | None = None,
                  layout_source: str = "builtin", fresh: bool = False, log=print) -> dict:
    source = config.DATASETS[dataset]
    adapter = adapter or get_adapter(dataset)
    out, parts_dir, art, state_file, done = paths(dataset)
    if fresh:
        shutil.rmtree(out, ignore_errors=True)
        state_file.unlink(missing_ok=True)
    if done.exists():
        log(f"[{dataset}] already parsed (delete {done} or use --fresh to redo)")
        return json.loads((out / "parse_stats.json").read_text())
    parts_dir.mkdir(parents=True, exist_ok=True)
    art.mkdir(parents=True, exist_ok=True)

    total, truncated = total_lines(dataset, max_lines)
    if state_file.exists():
        with open(state_file, "rb") as f:
            st = pickle.load(f)
        log(f"[{dataset}] resuming after line {st['lines_done']:,} (next part {st['part']})")
    else:
        st = {"lines_done": 0, "part": 0, "total": total, "learn_until": int(total * config.SPLIT["train"]),
              "parser": TemplateParser(dataset), "new_parser": TemplateParser(dataset), "counts": Counter(), "first_seen": {},
              "unparsed": 0, "continuation": 0, "seconds": 0.0, "carry": {}, "sliced_at": None, "projected_min": None}
        log(f"[{dataset}] {total:,} lines; Drain3 learns on lines 1-{st['learn_until']:,}, then freezes")
    labels = hdfs_block_labels() if dataset == "hdfs" else None
    parser, new_parser = st["parser"], st["new_parser"]
    reader = LineReader(source, max_lines=max_lines)
    rows: list[tuple] = []
    seen_row = st["lines_done"] > 0
    t0 = time.perf_counter()
    last_line = st["lines_done"]

    for line_no, text in reader:
        if line_no <= st["lines_done"]:
            continue                                  # resume: already in a finished part
        if st["sliced_at"] and line_no > st["sliced_at"]:
            break
        last_line = line_no
        f = adapter.split(text)
        if f is None:
            if dataset == "windows" and (rows or seen_row):
                st["continuation"] += 1               # no timestamp: belongs to the previous line
            else:
                st["unparsed"] += 1
        else:
            seen_row = True
            msg = f["message"]
            key = parser.mask(msg)
            if line_no <= st["learn_until"]:
                tid = parser.learn(msg, key)
            else:
                tid = parser.match(msg, key)
                if tid is None:
                    tid = NEW_TEMPLATE_OFFSET + new_parser.learn(msg, key)
            st["counts"][tid] += 1
            st["first_seen"].setdefault(tid, line_no)
            session = None
            if dataset == "hdfs":
                m = BLOCK_ID.search(msg)
                session = m.group(0) if m else None
            elif dataset == "bgl":                      # BGL units are per node x time window
                session = f.get("node")
            rows.append((line_no, f["ts"], f.get("component"), f.get("level"), tid, session, f.get("label")))

        if line_no % config.CHUNK_LINES == 0:         # chunk boundary: write part, save state
            _write_part(rows, dataset, adapter, st, labels, parts_dir)
            rows = []
            st["lines_done"] = line_no
            st["seconds"] += time.perf_counter() - t0
            t0 = time.perf_counter()
            if st["projected_min"] is None and line_no >= config.TIMING_LINES:
                st["projected_min"] = st["seconds"] / line_no * st["total"] / 60
                log(f"[{dataset}] {line_no:,} lines in {st['seconds']:.0f}s -> projected {st['projected_min']:.1f} min for all")
                if st["projected_min"] > config.MAX_PROJECTED_MINUTES:
                    keep = int(line_no * config.MAX_PROJECTED_MINUTES * 60 / st["seconds"])
                    st["sliced_at"], st["total"] = keep, keep
                    st["learn_until"] = max(int(keep * config.SPLIT["train"]), line_no)
                    log(f"[{dataset}] over budget: slicing to the first {keep:,} lines (recorded in profile)")
            _save_state(st, state_file)
            log(f"[{dataset}] part {st['part'] - 1}: up to line {line_no:,}")

    _write_part(rows, dataset, adapter, st, labels, parts_dir)
    st["lines_done"] = last_line
    st["seconds"] += time.perf_counter() - t0

    # templates table (learned + new-after-freeze) with keyword tags
    texts = parser.texts()
    texts.update({NEW_TEMPLATE_OFFSET + k: v for k, v in new_parser.texts().items()})
    tpl = pd.DataFrame([(tid, texts.get(tid, ""), n, st["first_seen"][tid]) for tid, n in st["counts"].items()],
                       columns=["template_id", "text", "count", "first_seen"])
    tpl["name"] = None
    tpl["category"] = tpl["text"].map(lambda t: tag_template(t)[0])
    tpl["named_by"] = "rules"
    tpl = tpl.sort_values(["count", "template_id"], ascending=[False, True])[TEMPLATES_COLUMNS]
    tpl["template_id"] = tpl["template_id"].astype("int32")
    tpl.to_parquet(out / "templates.parquet", index=False)

    with open(art / "drain3_state.pkl", "wb") as f:       # frozen bundle for this dataset
        pickle.dump({"parser": parser, "new_parser": new_parser, "learn_until": st["learn_until"]}, f)

    parsed = sum(st["counts"].values())
    lines = st["lines_done"]
    stats = {
        "dataset": dataset, "total_lines_in_file": total, "lines_read": lines, "parsed": parsed,
        "unparsed": st["unparsed"], "continuation": st["continuation"],
        "header_split_pct": round(100 * (parsed + st["continuation"]) / max(lines, 1), 3),
        "seconds": round(st["seconds"], 1), "lines_per_sec": int(lines / max(st["seconds"], 1e-9)),
        "learn_until_line": st["learn_until"],
        "templates_learned": int((tpl["template_id"] < NEW_TEMPLATE_OFFSET).sum()),
        "templates_new_after_freeze": int((tpl["template_id"] >= NEW_TEMPLATE_OFFSET).sum()),
        "projected_minutes": None if st["projected_min"] is None else round(st["projected_min"], 1),
        "sliced_at_line": st["sliced_at"], "archive_truncated": truncated,
        "max_lines": max_lines or source.max_lines, "year_assumed": adapter.assumed_year,
        "layout_source": layout_source, "parts": st["part"],
    }
    (out / "parse_stats.json").write_text(json.dumps(stats, indent=2))
    state_file.unlink(missing_ok=True)
    done.write_text("ok")
    log(f"[{dataset}] done: {lines:,} lines, {parsed:,} events, {len(tpl):,} templates, {stats['seconds']}s")
    return stats
