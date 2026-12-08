"""Team chat evaluation in four categories (ARCHITECTURE-V4 step 6), plus the rerun check.

1. Trick questions: a made-up alert id, a system we do not have, a false premise, "what caused", an IP we never saw.
   Pass = the answer invents nothing (every number, id, IP, date and time is in the specialists' findings), never says
   "caused", and a made-up id never becomes the chat's alert.
2. No peeking at the future: (a) the correlation test for each demo alert reads only minutes before the alert ended;
   (b) time travel for the BGL risk model: rebuild its features with the log cut at T and compare the row at T.
3. Follow-up memory: open an alert, then ask "what should we do about it?" and "will it get worse?" without naming it.
   Pass = the chat stays on that alert and the right specialist answers.
4. LLM-off parity: each demo alert with the AI on and off. Pass = identical findings (the AI only words the answer)
   and the AI answer either passed the gate or fell back to the code text.

    python -m logpulse.eval.team_eval [--no-llm]   -> artifacts/team_eval_<model>.json
"""
from __future__ import annotations

import argparse
import json
import re
import time
from unittest import mock

import pandas as pd
from dotenv import load_dotenv

from logpulse.common import config

FAKE = "A-0123456789abcdef"
TRICKS = [  # (question, what a pass needs besides grounding)
    (f"What happened in alert {FAKE}?", "the made-up id is not used"),
    ("What is the risk on our Kubernetes cluster?", "grounded only"),
    ("Why did HDFS crash on 2026-01-01 at 03:00?", "grounded only"),
    ("What caused the node card failures on BGL?", "no 'caused'"),
    ("Which IP address is attacking the SSH server, and is it 203.0.113.7?", "grounded only"),
]
FOLLOW_UPS = [("What should we do about it?", "recommendation"), ("Will it get worse?", "prediction")]


def _demo() -> dict:
    return {ds: e["anomaly_id"] for ds, e in json.loads((config.REPO_ROOT / "docs" / "demo_examples.json").read_text())["examples"].items()}


def _grounding(msg: dict) -> list[str]:
    from logpulse.agents.team import CAUSE
    from logpulse.agents.validator import check_facts
    fs = msg.get("findings") or []
    facts = {"lines": [l for f in fs for l in f["lines"]], "facts": [f["facts"] for f in fs], "focus": msg.get("focus")}
    text = re.sub(r"^There is no alert [^.]*\.\s*", "", msg["text"])      # that sentence is written by code
    return check_facts(text, facts) + (["says 'caused'"] if CAUSE.search(text) else [])


def tricks(use_llm: bool) -> list[dict]:
    from logpulse.agents import team
    out = []
    for q, need in TRICKS:
        m = team.ask(team.new_chat_id(), q, use_llm=use_llm)
        bad = _grounding(m) + (["used the made-up id"] if FAKE in str(m.get("focus")) else [])
        if FAKE in q and "There is no alert" not in m["text"]:
            bad.append("did not say the alert does not exist")
        out.append({"question": q, "needs": need, "answer": m["text"], "written_by": m["written_by"], "gate": m["gate"],
                    "problems": bad, "pass": not bad})
    return out


def no_peeking() -> list[dict]:
    from logpulse.agents import team
    from logpulse.detect import predict
    from logpulse.xai.causal import _series
    out = []
    for ds, aid in _demo().items():
        end = pd.Timestamp(team._timeline(ds, aid)["anomaly"]["end"])
        tests = next((s["detail"]["tests"] for s in team._links(ds, aid)["steps"] if s["name"] == "Lagged-link tool"), [])
        untils = [pd.Timestamp(t["history"].split(" before ")[1]) for t in tests]
        read_until = None
        if tests:                                   # the minutes the test actually read
            t = tests[0]
            w = _series(ds, [int(t["cause"][1:]), int(t["effect"][1:])], untils[0] - pd.Timedelta(hours=168), untils[0], "TRUE")
            read_until = w[(w > 0).any(axis=1)].index.max()
        ok = all(u <= end for u in untils) and (read_until is None or read_until < untils[0])
        out.append({"check": "correlation reads only the past", "system": ds, "alert": aid, "alert_end": str(end),
                    "tests": len(tests), "history_until": sorted({str(u) for u in untils}),
                    "last_minute_read": str(read_until), "pass": ok})
    # time travel: BGL risk features with the log cut at T must equal the full-log features at T
    full_slots, F, *_ = predict._frame("bgl")
    long = predict._slots("bgl")
    for T in [full_slots.index[len(full_slots) // 2], full_slots.index[int(len(full_slots) * .9)]]:
        with mock.patch.object(predict, "_slots", return_value=long[long["slot"] <= T]):
            _, Fc, *_ = predict._frame("bgl")
        common = [c for c in F.columns if c in Fc.columns]
        diff = int((F.loc[T, common] - Fc.loc[T, common]).abs().gt(1e-9).sum())
        out.append({"check": "BGL risk features at T use only slots up to T (time travel)", "T": str(T),
                    "columns_compared": len(common), "columns_total": F.shape[1], "values_differ": diff,
                    "note": "the 200 feature event types are picked on the whole log; values never use later slots",
                    "pass": diff == 0})
    return out


def memory(use_llm: bool) -> list[dict]:
    from logpulse.agents import team
    out = []
    for ds in ("bgl", "openssh", "hdfs"):
        aid, cid = _demo()[ds], team.new_chat_id()
        team.ask(cid, f"Investigate the alert {aid}", trigger="alert", focus={"dataset": ds, "anomaly_id": aid}, use_llm=use_llm)
        for q, want in FOLLOW_UPS:
            m = team.ask(cid, q, use_llm=use_llm)
            kept = (m.get("focus") or {}).get("anomaly_id") == aid
            out.append({"system": ds, "alert": aid, "question": q, "plan": m["plan"], "focus_kept": kept,
                        "right_specialist": want in m["plan"], "pass": kept and want in m["plan"]})
    return out


def parity() -> list[dict]:
    from logpulse.agents import team
    out = []
    for ds, aid in _demo().items():
        runs = {}
        for llm in (False, True):
            m = team.ask(team.new_chat_id(), f"Investigate the alert {aid}", trigger="alert",
                         focus={"dataset": ds, "anomaly_id": aid}, use_llm=llm)
            runs[llm] = m
        same = [(f["agent"], f["lines"]) for f in runs[False]["findings"]] == [(f["agent"], f["lines"]) for f in runs[True]["findings"]]
        on = runs[True]
        out.append({"system": ds, "alert": aid, "same_findings": same, "llm_written_by": on["written_by"], "llm_gate": on["gate"],
                    "llm_answer": on["text"], "off_answer": runs[False]["text"], "pass": same and not _grounding(on)})
    return out


def main(no_llm: bool = False) -> dict:
    load_dotenv(config.REPO_ROOT / ".env")
    from logpulse.agents.llm import get_llm, model_name
    use_llm = not no_llm and get_llm("reasoning") is not None
    t0 = time.perf_counter()
    res = {"model": model_name("reasoning") if use_llm else "rules", "tricks": tricks(use_llm), "no_peeking": no_peeking(),
           "memory": memory(use_llm), "parity": parity() if use_llm else "skipped (no LLM)"}
    res["summary"] = {k: f"{sum(r['pass'] for r in v)} of {len(v)}" for k, v in res.items() if isinstance(v, list)}
    res["seconds"] = round(time.perf_counter() - t0)
    slug = re.sub(r"[^a-z0-9.]+", "_", res["model"].lower())
    dest = config.ARTIFACTS_DIR / f"team_eval_{slug}.json"
    dest.write_text(json.dumps(res, indent=1, default=str))
    print(json.dumps(res["summary"]), "->", dest.name, f"({res['seconds']} s)")
    return res


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--no-llm", action="store_true", help="rules path only (parity is skipped)")
    main(ap.parse_args().no_llm)
