"""Parser agent: decide each dataset's header layout (design: docs/PARSER-AGENT.md).

1 reuse a saved layout.json if it still passes the test
2 LLM path (only with a key): sample 200 lines spread over the first chunk, LLM fills a LayoutSpec,
  code compiles it into a pattern, test on the whole first chunk; up to 3 tries with failing lines fed back
3 otherwise the built-in adapter, tested the same way
The decision is saved, so reruns never call the LLM again.
"""
from __future__ import annotations

import json
import random
import re
from typing import Literal

import pandas as pd
from pydantic import BaseModel

from logpulse.agents.llm import get_llm, model_name
from logpulse.agents.tools import mask_for_llm
from logpulse.common import config
from logpulse.ingest.adapters import Adapter, get_adapter
from logpulse.ingest.archive import LineReader

SAMPLE_SIZE = 200
MAX_TRIES = 3
PASS_PCT = 99.0
REQUIRED_GROUPS = {"bgl": {"label"}}


class LayoutField(BaseModel):
    kind: Literal["literal", "timestamp", "level", "component", "pid", "word", "skip", "label", "message"]
    text: str | None = None      # literal text
    format: str | None = None    # strptime format for timestamp
    until: str | None = None     # component ends right before this text


class LayoutSpec(BaseModel):
    fields: list[LayoutField]
    year_in_timestamp: bool = True


_TS_PARTS = {"%Y": r"\d{4}", "%y": r"\d{2}", "%m": r"\d{1,2}", "%d": r"\d{1,2}", "%H": r"\d{1,2}",
             "%M": r"\d{1,2}", "%S": r"\d{1,2}", "%f": r"\d{1,6}", "%b": r"[A-Za-z]{3}", "%j": r"\d{1,3}"}


def _ts_regex(fmt: str) -> str:
    out, i = [], 0
    while i < len(fmt):
        two = fmt[i:i + 2]
        if two in _TS_PARTS:
            out.append(_TS_PARTS[two]); i += 2
        elif fmt[i] == " ":
            out.append(r"\s+"); i += 1
        else:
            out.append(re.escape(fmt[i])); i += 1
    return "".join(out)


def compile_spec(spec: LayoutSpec) -> tuple[str, str, int | None]:
    """LayoutSpec -> (regex pattern, ts_format, assumed_year). Raises ValueError if the spec is unusable."""
    if not spec.fields or spec.fields[-1].kind != "message":
        raise ValueError("last field must be the message")
    parts, ts_format = ["^"], None
    for f in spec.fields:
        if f.kind == "literal":
            parts.append(re.escape(f.text or ""))
        elif f.kind == "timestamp":
            if not f.format:
                raise ValueError("timestamp needs a format")
            ts_format = f.format
            parts.append(f"(?P<ts>{_ts_regex(f.format)})")
        elif f.kind == "level":
            parts.append(r"(?P<level>[A-Za-z]+)")
        elif f.kind == "component":
            parts.append(rf"(?P<component>.+?)(?={re.escape(f.until)})" if f.until else r"(?P<component>\S+)")
        elif f.kind == "pid":
            parts.append(r"(?P<pid>\d+)")
        elif f.kind == "label":
            parts.append(r"(?P<label>\S+)")
        elif f.kind in ("word", "skip"):
            parts.append(r"\S+")
        elif f.kind == "message":
            parts.append(r"(?P<message>.*)$")
    if ts_format is None:
        raise ValueError("no timestamp field")
    pattern = "".join(parts)
    re.compile(pattern)
    return pattern, ts_format, (None if spec.year_in_timestamp else config.ASSUMED_YEAR)


def adapter_from_layout(dataset: str, layout: dict) -> Adapter:
    return Adapter(dataset, re.compile(layout["pattern"]), layout["ts_format"], layout.get("assumed_year"))


def test_layout(dataset: str, adapter: Adapter, lines: list[str]) -> dict:
    """Pass rule from docs/PARSER-AGENT.md section 6, measured on the whole first chunk."""
    split, failing, continuation = [], [], 0
    for text in lines:
        f = adapter.split(text)
        if f is None:
            if dataset == "windows" and split:
                continuation += 1
            else:
                failing.append(text)
        else:
            split.append(f)
    n = max(len(lines), 1)
    df = pd.DataFrame(split) if split else pd.DataFrame(columns=["ts", "message"])
    raw = df["ts"].astype("string") if len(df) else pd.Series([], dtype="string")
    if adapter.assumed_year is None:
        ts = pd.to_datetime(raw, format=adapter.ts_format, errors="coerce")
    else:
        ts = pd.to_datetime(f"{adapter.assumed_year} " + raw, format="%Y " + adapter.ts_format, errors="coerce")
    m = {
        "lines_tested": len(lines),
        "split_pct": round(100 * (len(split) + continuation) / n, 3),
        "ts_parse_pct": round(100 * ts.notna().mean(), 3) if len(df) else 0.0,
        "components": int(df["component"].nunique()) if "component" in df else 0,
        "message_nonempty_pct": round(100 * (df["message"].str.len() > 0).mean(), 3) if len(df) else 0.0,
        "continuation": continuation,
        "missing_groups": sorted(REQUIRED_GROUPS.get(dataset, set()) - set(df.columns)),
    }
    m["pass"] = bool(m["split_pct"] >= PASS_PCT and m["ts_parse_pct"] >= PASS_PCT
                     and m["components"] < 0.05 * n and m["message_nonempty_pct"] >= PASS_PCT
                     and not m["missing_groups"])
    m["failing_examples"] = failing[:20]
    return m


# One worked example in the prompt (a made-up system, not one of our datasets). It compiles with compile_spec.
EXAMPLE_LINE = "2024-01-05 10:22:01 WARN [worker-3] Disk almost full"
EXAMPLE_SPEC = json.dumps({"fields": [
    {"kind": "timestamp", "format": "%Y-%m-%d %H:%M:%S"}, {"kind": "literal", "text": " "}, {"kind": "level"},
    {"kind": "literal", "text": " ["}, {"kind": "component", "until": "]"}, {"kind": "literal", "text": "] "},
    {"kind": "message"}], "year_in_timestamp": True})


def _invalid_feedback(e: Exception) -> str:
    return f"Your previous answer was rejected before testing: {str(e)[:200]}. Follow the rules and the example."


def _propose(llm, dataset: str, sample: list[str], feedback: str | None) -> LayoutSpec:
    prompt = (
        "You describe the fixed header of log lines so code can split header from message.\n"
        "Return a LayoutSpec: an ordered list of fields. Kinds: literal (exact text incl. spaces/brackets), "
        "timestamp (strptime format), level, component (use `until` if it can contain spaces), pid, word, skip, "
        "label, message (always last). Set year_in_timestamp=false if the timestamp has no year.\n"
        "Rules: the timestamp is ONE field of kind timestamp with a strptime format (never a literal); every space, "
        "bracket or colon between fields is a literal field; the last field is kind message.\n"
        f"Example (a different system). Line: {EXAMPLE_LINE}\nLayoutSpec: {EXAMPLE_SPEC}\n"
        f"Dataset: {dataset}. Sample lines (IPs and hosts masked):\n" + "\n".join(sample[:SAMPLE_SIZE])
        + (f"\n\nYour previous layout failed the test:\n{feedback}" if feedback else ""))
    return llm.with_structured_output(LayoutSpec).invoke(prompt)


def run_parser_agent(dataset: str, log=print) -> dict:
    art = config.artifacts_dir(dataset)
    art.mkdir(parents=True, exist_ok=True)
    layout_file = art / "layout.json"
    first_chunk = [t for _, t in LineReader(config.DATASETS[dataset], max_lines=config.CHUNK_LINES)]
    attempts: list[dict] = []

    if layout_file.exists():
        saved = json.loads(layout_file.read_text())
        m = test_layout(dataset, adapter_from_layout(dataset, saved), first_chunk)
        attempts.append({"source": "saved", **{k: v for k, v in m.items() if k != "failing_examples"}})
        if m["pass"]:
            log(f"[{dataset}] parser agent: saved layout still passes ({m['split_pct']}% split), no LLM call")
            return {**saved, "decided_by": "saved", "last_test": attempts[-1]}

    builtin = get_adapter(dataset)
    mb = test_layout(dataset, builtin, first_chunk)
    best = {"pattern": builtin.pattern.pattern, "ts_format": builtin.ts_format,
            "assumed_year": builtin.assumed_year, "decided_by": "builtin", "metrics": mb}

    llm = get_llm()
    if llm is not None:
        sample = [mask_for_llm(t) for t in random.Random(config.SEED).sample(first_chunk, min(SAMPLE_SIZE, len(first_chunk)))]
        feedback = None
        for attempt in range(1, MAX_TRIES + 1):
            try:
                spec = _propose(llm, dataset, sample, feedback)
                pattern, ts_format, year = compile_spec(spec)
                m = test_layout(dataset, Adapter(dataset, re.compile(pattern), ts_format, year), first_chunk)
                attempts.append({"source": f"llm try {attempt}", **{k: v for k, v in m.items() if k != "failing_examples"}})
                if m["pass"]:
                    if m["split_pct"] > mb["split_pct"] or not mb["pass"]:
                        best = {"pattern": pattern, "ts_format": ts_format, "assumed_year": year,
                                "decided_by": "llm", "metrics": m, "spec": spec.model_dump()}
                    break
                feedback = json.dumps({k: v for k, v in m.items() if k != "failing_examples"}) + "\nFailing lines:\n" + \
                    "\n".join(mask_for_llm(x) for x in m["failing_examples"])
            except Exception as e:  # invalid JSON, bad format, timeout: counts as a try
                attempts.append({"source": f"llm try {attempt}", "error": str(e)[:200]})
                feedback = _invalid_feedback(e)   # the error goes back to the LLM
    attempts.append({"source": "builtin", **{k: v for k, v in mb.items() if k != "failing_examples"}})

    layout = {"dataset": dataset, **{k: v for k, v in best.items() if k != "metrics"},
              "metrics": {k: v for k, v in best["metrics"].items() if k != "failing_examples"},
              "parse_quality": "ok" if best["metrics"]["pass"] else "low",
              "llm_model": model_name(), "attempts": attempts}
    layout_file.write_text(json.dumps(layout, indent=2))
    log(f"[{dataset}] parser agent: {layout['decided_by']} layout, {layout['metrics']['split_pct']}% split "
        f"on {layout['metrics']['lines_tested']:,} lines, quality {layout['parse_quality']}")
    return layout


def dry_run_llm(dataset: str, n_lines: int = 20_000) -> dict:
    """Dashboard demo: the same LLM path as run_parser_agent (propose -> compile -> test -> feed back failures),
    on the first n_lines of the dataset. Writes nothing; the saved layout.json is untouched."""
    import time
    llm = get_llm()
    if llm is None:
        return {"error": "LLM_MODEL is not set: the Parser agent would use the built-in adapter", "attempts": []}
    lines = [t for _, t in LineReader(config.DATASETS[dataset], max_lines=n_lines)]
    sample = [mask_for_llm(t) for t in random.Random(config.SEED).sample(lines, min(SAMPLE_SIZE, len(lines)))]
    attempts, feedback = [], None
    for attempt in range(1, MAX_TRIES + 1):
        t0 = time.perf_counter()
        try:
            spec = _propose(llm, dataset, sample, feedback)
            pattern, ts_format, year = compile_spec(spec)
            m = test_layout(dataset, Adapter(dataset, re.compile(pattern), ts_format, year), lines)
            attempts.append({"try": attempt, "LLM fields": " · ".join(f.kind for f in spec.fields),
                             "ts format": ts_format, "split %": m["split_pct"], "timestamp ok %": m["ts_parse_pct"],
                             "components": m["components"], "pass": m["pass"],
                             "seconds": round(time.perf_counter() - t0, 1), "regex": pattern[:160]})
            if m["pass"]:
                break
            feedback = json.dumps({k: v for k, v in m.items() if k != "failing_examples"}) + "\nFailing lines:\n" + \
                "\n".join(mask_for_llm(x) for x in m["failing_examples"])
        except Exception as e:  # invalid output or a bad format counts as a try, like in the real run
            attempts.append({"try": attempt, "error": str(e)[:160], "pass": False,
                             "seconds": round(time.perf_counter() - t0, 1)})
            feedback = _invalid_feedback(e)
    return {"lines_tested": len(lines), "attempts": attempts, "passed": any(a.get("pass") for a in attempts),
            "model": model_name()}
