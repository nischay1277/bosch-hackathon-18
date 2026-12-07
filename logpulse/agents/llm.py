"""The only place that creates the LLM. No key / no LLM_MODEL -> None, and every agent uses its rules path."""
from __future__ import annotations

import os

from logpulse.common import config  # noqa: F401  (loads .env)

LLM_TIMEOUT_S = 30


def get_llm():
    model = os.environ.get("LLM_MODEL", "").strip()
    if not model:
        return None
    try:
        from langchain.chat_models import init_chat_model
    except ImportError:
        return None   # provider packages not installed yet
    try:
        return init_chat_model(model, timeout=LLM_TIMEOUT_S, max_retries=1, temperature=0)
    except Exception:
        return None


def model_name() -> str:
    return os.environ.get("LLM_MODEL", "").strip() or "none (rules path)"
