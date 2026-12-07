"""Plain-English names for event types (templates.name / named_by).

The LLM names the most frequent templates (plus any it is asked about) in small batches; names are cached in
artifacts/<ds>/template_names.json keyed by the template text, so reruns never call the LLM again. Every other
template gets a rules name (its first literal words). A name may not contain digits (the LLM never adds numbers).
This is a pipeline step: it is the only code that rewrites templates.parquet after parsing.
"""
from __future__ import annotations

import json
import re

import pandas as pd
from pydantic import BaseModel, Field

from logpulse.common import config

TOP_N = 40
BATCH = 10
MASK = re.compile(r"<[A-Z*]+>|<\*>")


class TemplateName(BaseModel):
    template_id: int
    name: str = Field(description="3-6 plain English words saying what happened, no numbers")


class TemplateNames(BaseModel):
    names: list[TemplateName]


def rules_name(text: str) -> str:
    words = re.findall(r"[A-Za-z][A-Za-z_\-]*", MASK.sub(" ", text))
    return " ".join(words[:6]) or "unnamed event"


def _ok(name: str) -> bool:
    return 2 <= len(name.split()) <= 8 and not re.search(r"\d", name) and len(name) <= 60


def name_templates(dataset: str, extra_ids: list[int] | None = None, log=print) -> dict:
    from logpulse.agents.llm import get_llm
    from logpulse.agents.tools import mask_for_llm
    path = config.processed_dir(dataset) / "templates.parquet"
    tpl = pd.read_parquet(path)
    cache_path = config.artifacts_dir(dataset) / "template_names.json"
    cache = json.loads(cache_path.read_text()) if cache_path.exists() else {}
    want = tpl.sort_values("count", ascending=False).head(TOP_N)["template_id"].tolist() + list(extra_ids or [])
    todo = tpl[tpl["template_id"].isin(want) & ~tpl["text"].isin(cache)]
    llm, called, failed = get_llm(), 0, 0
    if llm is not None and len(todo):
        namer = llm.with_structured_output(TemplateNames)
        for i in range(0, len(todo), BATCH):
            chunk = todo.iloc[i:i + BATCH]
            listing = "\n".join(f"{r.template_id}: {mask_for_llm(r.text)[:200]}" for r in chunk.itertuples())
            try:
                out = namer.invoke(f"These are log message templates from a {dataset} system (<*>, <IP>, <NUM> are "
                                   f"placeholders). Give each a short plain-English name (3-6 words, no numbers).\n"
                                   + listing)
                called += 1
                texts = dict(zip(chunk["template_id"], chunk["text"]))
                for n in out.names:
                    if n.template_id in texts and _ok(n.name.strip()):
                        cache[texts[n.template_id]] = n.name.strip()
            except Exception:
                failed += 1
        cache_path.write_text(json.dumps(cache, indent=1))
    tpl["name"] = tpl["text"].map(cache)
    tpl["named_by"] = tpl["name"].notna().map({True: "llm", False: "rules"})
    tpl["name"] = tpl["name"].fillna(tpl["text"].map(rules_name))
    tmp = path.with_suffix(".tmp")
    tpl.to_parquet(tmp, index=False)
    tmp.replace(path)
    res = {"llm_named": int((tpl["named_by"] == "llm").sum()), "rules_named": int((tpl["named_by"] == "rules").sum()),
           "llm_calls": called, "llm_failures": failed}
    log(f"[{dataset}] template names: {res}")
    return res
