"""Log-level normalisation and keyword tags on template text (rules path; LLM naming comes later)."""
from __future__ import annotations

import re

LEVEL_MAP = {
    "INFO": "INFO", "INFORMATION": "INFO", "NOTICE": "INFO",
    "WARN": "WARN", "WARNING": "WARN",
    "ERR": "ERROR", "ERROR": "ERROR", "SEVERE": "ERROR", "FAILURE": "ERROR",
    "FATAL": "FATAL", "CRITICAL": "FATAL", "DEBUG": "DEBUG",
}
ERROR_LEVELS = ("ERROR", "FATAL")

# Order = priority for the single `category` column (first match wins).
CATEGORY_PATTERNS = {
    "error": r"\b(?:error|errors|fail(?:ed|ure|s)?|exception|fatal|panic|corrupt(?:ed)?|abort(?:ed)?)\b",
    "security": r"\b(?:password|auth\w*|invalid user|denied|refused|break-in|illegal)\b",
    "timeout": r"\b(?:timeout|timed out|expired)\b",
    "restart": r"\b(?:restart\w*|reboot\w*|shutdown|shutting down|starting|started|stopped|initializ\w*)\b",
    "warning": r"\bwarn(?:ing)?\b",
    "performance": r"\b(?:slow|latency|delay(?:ed)?|lifetime|bytes)\b",
}
_COMPILED = {k: re.compile(p, re.IGNORECASE) for k, p in CATEGORY_PATTERNS.items()}


def tag_template(text: str) -> tuple[str, list[str]]:
    """(category, all matching tags) for one template text."""
    hits = [name for name, rx in _COMPILED.items() if rx.search(text or "")]
    return (hits[0] if hits else "other"), hits


def normalise_level(level: str | None) -> str:
    if not level:
        return "n/a"
    up = level.upper()
    return LEVEL_MAP.get(up, up)
