"""Parser accuracy on HDFS against the official templates in HDFS_v1.zip (preprocessed/HDFS.log_templates.csv).

Ground truth per line = the official template whose pattern matches the message.
Grouping accuracy (GA): share of lines whose predicted group holds exactly the same lines as their true group.
Parsing accuracy (PA): share of lines whose predicted template has the same literal words as the true one.
Measured on the first N lines (default 500,000) so it runs in about a minute.
"""
from __future__ import annotations

import re
import zipfile

import pandas as pd

from logpulse.common import config
from logpulse.ingest.adapters import get_adapter
from logpulse.ingest.archive import LineReader

MASK = re.compile(r"<[A-Z*]+>|<\*>")


def official_templates() -> pd.DataFrame:
    src = config.DATASETS["hdfs"]
    with zipfile.ZipFile(src.path) as zf, zf.open(config.HDFS_TEMPLATES_MEMBER) as f:
        df = pd.read_csv(f)
    df["regex"] = df["EventTemplate"].map(
        lambda t: re.compile("^" + r"(.*?)".join(re.escape(p) for p in t.split("[*]")) + "$"))
    # more literal text first, so specific templates win over generic ones
    df["literal_len"] = df["EventTemplate"].str.replace("[*]", "", regex=False).str.len()
    return df.sort_values("literal_len", ascending=False).reset_index(drop=True)


def _norm(t: str) -> str:
    """Literal words only. The official HDFS templates fold spaces/dots into [*] ("[*]BLOCK* NameSystem[*]addStoredBlock"),
    so we compare the sequence of literal words, with every wildcard/mask removed."""
    return " ".join(re.findall(r"[A-Za-z]+", MASK.sub(" ", t.replace("[*]", " "))))


def hdfs_parser_accuracy(n_lines: int = 500_000) -> dict:
    tpl = official_templates()
    adapter = get_adapter("hdfs")
    truth = {}
    for line_no, text in LineReader(config.DATASETS["hdfs"], max_lines=n_lines):
        f = adapter.split(text)
        if f is None:
            continue
        for row in tpl.itertuples():
            if row.regex.match(f["message"]):
                truth[line_no] = row.EventId
                break
    out = config.processed_dir("hdfs")
    ev = pd.read_parquet(out / "events", columns=["line_no", "template_id"], filters=[("line_no", "<=", n_lines)])
    texts = pd.read_parquet(out / "templates.parquet").set_index("template_id")["text"]
    ev["truth"] = ev["line_no"].map(truth)
    ev = ev.dropna(subset=["truth"])
    # GA: a line is correct if its predicted group and its true group contain exactly the same lines
    pred_sets = ev.groupby("template_id")["line_no"].apply(frozenset)
    true_sets = ev.groupby("truth")["line_no"].apply(frozenset)
    ok_groups = {p for p, s in pred_sets.items() if any(s == t for t in true_sets.values)}
    ga = ev["template_id"].isin(ok_groups).mean()
    true_text = tpl.set_index("EventId")["EventTemplate"].map(_norm)
    pa = (ev["template_id"].map(texts).map(_norm) == ev["truth"].map(true_text)).mean()
    result = {"dataset": "hdfs", "lines_checked": int(len(ev)), "official_templates": int(len(tpl)),
              "official_templates_seen": int(ev["truth"].nunique()), "predicted_templates_seen": int(ev["template_id"].nunique()),
              "grouping_accuracy": round(float(ga), 4), "parsing_accuracy": round(float(pa), 4)}
    import json
    (config.artifacts_dir("hdfs") / "parser_accuracy.json").write_text(json.dumps(result, indent=2))
    return result
