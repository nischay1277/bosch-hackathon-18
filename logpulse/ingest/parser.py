"""Drain3 template miner with a fixed, deterministic config.

learn (train period) -> freeze -> match (rest). A cache from masked message to template_id means
repeated messages skip Drain3. After the freeze, lines that match no template are clustered by a
second miner and get ids >= NEW_TEMPLATE_OFFSET: those are the "new event types" (detector D1).
"""
from __future__ import annotations

import logging

from drain3 import TemplateMiner
from drain3.masking import MaskingInstruction
from drain3.template_miner_config import TemplateMinerConfig

logging.getLogger("drain3").setLevel(logging.WARNING)

NEW_TEMPLATE_OFFSET = 100_000   # template_id >= this = first seen after the freeze

# Masks run before Drain3 sees a message, so changing values (IDs, IPs, numbers) don't split templates.
# Order matters: specific patterns first, plain numbers last.
MASKS = [
    (r"blk_-?\d+", "BLK"),
    (r"(?<![\w.])\d{1,3}(?:\.\d{1,3}){3}(?::\d+)?(?![\w.])", "IP"),
    (r"0x[0-9a-fA-F]+", "HEX"),
    (r"(?<![\w.])[-+]?\d+(?:\.\d+)?(?![\w.])", "NUM"),
]

# Per-dataset masks, applied before the shared ones (each system bundle has its own frozen parser).
EXTRA_MASKS = {
    # Proxifier names a host:port in every connection line. Without this mask a host that keeps recurring
    # (proxy.cse.cuhk.edu.hk:5070) becomes its own event type, so one event ("connection open through proxy")
    # was split into two and the test period looked like a new mix of events (D2 false positives).
    "proxifier": [(r"(?<![\w.-])[A-Za-z][\w-]*(?:\.[\w-]+)+:\d+(?![\w.])", "HOST")],
}


def make_miner(dataset: str | None = None) -> TemplateMiner:
    cfg = TemplateMinerConfig()
    cfg.drain_sim_th = 0.4          # how similar a message must be to join a template
    cfg.drain_depth = 4             # prefix-tree depth
    cfg.drain_max_children = 100
    cfg.masking_instructions = [MaskingInstruction(pattern, name)
                                for pattern, name in EXTRA_MASKS.get(dataset, []) + MASKS]
    cfg.mask_prefix, cfg.mask_suffix = "<", ">"
    cfg.parametrize_numeric_tokens = True
    cfg.profiling_enabled = False
    return TemplateMiner(persistence_handler=None, config=cfg)


class TemplateParser:
    def __init__(self, dataset: str | None = None) -> None:
        self.miner = make_miner(dataset)
        self.cache: dict[str, int] = {}   # masked message -> template id
        self.misses: set[str] = set()     # masked messages that matched nothing after the freeze

    def mask(self, message: str) -> str:
        return self.miner.masker.mask(message)

    def learn(self, message: str, key: str | None = None) -> int:
        """Learn mode: add the message (or reuse the cached id). Returns its template id."""
        key = key if key is not None else self.mask(message)
        tid = self.cache.get(key)
        if tid is None:
            tid = self.miner.add_log_message(message)["cluster_id"]
            self.cache[key] = tid
        return tid

    def match(self, message: str, key: str | None = None) -> int | None:
        """Frozen mode: id of an existing template that fits exactly, else None. Never changes templates."""
        key = key if key is not None else self.mask(message)
        if key in self.cache:
            return self.cache[key]
        if key in self.misses:
            return None
        cluster = self.miner.match(message, full_search_strategy="fallback")
        if cluster is None:
            self.misses.add(key)
            return None
        self.cache[key] = cluster.cluster_id
        return cluster.cluster_id

    def templates(self) -> list[tuple[int, str, int]]:
        """(template_id, template text, Drain3 cluster size), most frequent first."""
        rows = [(c.cluster_id, c.get_template(), c.size) for c in self.miner.drain.clusters]
        return sorted(rows, key=lambda r: (-r[2], r[0]))

    def texts(self) -> dict[int, str]:
        return {c.cluster_id: c.get_template() for c in self.miner.drain.clusters}
