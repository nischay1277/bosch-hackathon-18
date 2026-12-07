"""The only place that creates the LLM. No key / no LLM_MODEL -> None, and every agent uses its rules path."""
from __future__ import annotations

import os

from logpulse.common import config  # noqa: F401  (loads .env)

LLM_TIMEOUT_S = 60      # local models (Ollama) need longer on the first call while they load


def get_llm():
    model = os.environ.get("LLM_MODEL", "").strip()
    if not model:
        return None
    try:
        from langchain.chat_models import init_chat_model
    except ImportError:
        return None   # provider packages not installed yet
    try:
        # Ollama: fixed seed (repeatable), capped output (no runaway generations), a real client timeout
        extra = ({"seed": 42, "num_predict": 512, "num_ctx": 8192, "client_kwargs": {"timeout": LLM_TIMEOUT_S},
                  "keep_alive": "30m"}       # keep the model loaded between demo clicks (no cold start)
                 if model.startswith("ollama:") else {})
        return init_chat_model(model, timeout=LLM_TIMEOUT_S, max_retries=1, temperature=0, **extra)
    except Exception:
        return None


def model_name() -> str:
    return os.environ.get("LLM_MODEL", "").strip() or "none (rules path)"
