"""The only place that creates the LLM. No key / no LLM_MODEL -> None, and every agent uses its rules path."""
from __future__ import annotations

import os
import time
import urllib.request

from logpulse.common import config  # noqa: F401  (loads .env)

LLM_TIMEOUT_S = 60      # local models (Ollama) need longer on the first call while they load


def _model_for(role: str) -> str:
    """Model routing: 'reasoning' agents (multi-step tool use) may use a bigger model (LLM_MODEL_REASONING);
    everything else, and reasoning too when that variable is empty, uses LLM_MODEL."""
    base = os.environ.get("LLM_MODEL", "").strip()
    if role == "reasoning" and base:
        return os.environ.get("LLM_MODEL_REASONING", "").strip() or base
    return base


_UP = {"checked": 0.0, "ok": True}


def ollama_up() -> bool:
    """2-second health check, cached 30 s: if Ollama is down every agent goes straight to its rules path."""
    if time.time() - _UP["checked"] < 30:
        return _UP["ok"]
    host = (os.environ.get("OLLAMA_HOST") or "127.0.0.1:11434").strip()
    host = host if host.startswith("http") else "http://" + host
    host = host.replace("//0.0.0.0", "//127.0.0.1")         # a bind-all server address: call it locally
    if host.count(":") < 2:                                  # no port given: Ollama's default
        host = host.rstrip("/") + ":11434"
    try:
        urllib.request.urlopen(host.rstrip("/") + "/api/tags", timeout=2).close()
        ok = True
    except Exception:
        ok = False
    _UP.update(checked=time.time(), ok=ok)
    return ok


def get_llm(role: str = "fast"):
    model = _model_for(role)
    if not model:
        return None
    if model.startswith("ollama:") and not ollama_up():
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


def model_name(role: str = "fast") -> str:
    return _model_for(role) or "none (rules path)"
