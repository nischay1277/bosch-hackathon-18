"""Drain3 template miner with a fixed, deterministic config.

Phase 0: learn templates from a sample. Phase 1 adds learn on train -> freeze -> match the rest,
with a cache from masked message to template_id.
"""
from __future__ import annotations

import logging

from drain3 import TemplateMiner
from drain3.masking import MaskingInstruction
from drain3.template_miner_config import TemplateMinerConfig

logging.getLogger("drain3").setLevel(logging.WARNING)

# Masks run before Drain3 sees a message, so changing values (IDs, IPs, numbers) don't split templates.
# Order matters: specific patterns first, plain numbers last.
MASKS = [
    (r"blk_-?\d+", "BLK"),
    (r"(?<![\w.])\d{1,3}(?:\.\d{1,3}){3}(?::\d+)?(?![\w.])", "IP"),
    (r"0x[0-9a-fA-F]+", "HEX"),
    (r"(?<![\w.])[-+]?\d+(?:\.\d+)?(?![\w.])", "NUM"),
]


def make_miner() -> TemplateMiner:
    cfg = TemplateMinerConfig()
    cfg.drain_sim_th = 0.4          # how similar a message must be to join a template
    cfg.drain_depth = 4             # prefix-tree depth
    cfg.drain_max_children = 100
    cfg.masking_instructions = [MaskingInstruction(pattern, name) for pattern, name in MASKS]
    cfg.mask_prefix, cfg.mask_suffix = "<", ">"
    cfg.parametrize_numeric_tokens = True
    cfg.profiling_enabled = False
    return TemplateMiner(persistence_handler=None, config=cfg)


class TemplateParser:
    def __init__(self) -> None:
        self.miner = make_miner()

    def learn(self, message: str) -> int:
        """Add one message; returns its template (cluster) id."""
        return self.miner.add_log_message(message)["cluster_id"]

    def templates(self) -> list[tuple[int, str, int]]:
        """(template_id, template text, line count), most frequent first."""
        rows = [(c.cluster_id, c.get_template(), c.size) for c in self.miner.drain.clusters]
        return sorted(rows, key=lambda r: (-r[2], r[0]))
