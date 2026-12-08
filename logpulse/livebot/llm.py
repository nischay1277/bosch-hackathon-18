"""The chat model behind the agents: local Ollama (default) or hosted Groq, chosen in .env. Raises Unavailable if it fails.

LIVEBOT_LLM           ollama (default) | groq | off
LIVEBOT_OLLAMA_MODEL  a local model that supports tool calling (default qwen2.5:7b)
GROQ_API_KEYS         only for groq; tries the next key or model if one is busy
Restart the backend after changing any of these."""
import threading
import time

from langchain_groq import ChatGroq
from langchain_ollama import ChatOllama

from . import config, mask
from .keys import api_keys

MODELS = [("qwen/qwen3.8-27b", {"reasoning_effort": "none"}), ("openai/gpt-oss-120b", {"reasoning_effort": "low"}), ("openai/gpt-oss-20b", {"reasoning_effort": "low"})]
PROVIDER = config._setting("LIVEBOT_LLM", "ollama").strip().lower()
OLLAMA_MODEL = config._setting("LIVEBOT_OLLAMA_MODEL", "qwen2.5:7b")
OLLAMA_TIMEOUT_S = 120      # a laptop model is slower than Groq, and parallel agents wait their turn
OFF = PROVIDER == "off"     # True = run the whole team without any chat AI
_dead, _cool, _lock = set(), {}, threading.Lock()
USAGE = {"calls": 0, "tokens": 0, "failures": 0}


PLAIN = str.maketrans({"\u2019": "'", "\u2018": "'", "\u201c": '"', "\u201d": '"', "\u2010": "-", "\u2011": "-", "\u2014": ", ", "\u202f": " ", "\u00a0": " ", "\u2248": "about "})


class Unavailable(Exception):
    pass


def private(m):
    """A copy of a message with every server address hidden."""
    update = {"content": mask.hide(m.content), "additional_kwargs": {}}
    if getattr(m, "tool_calls", None):
        update["tool_calls"] = [{**c, "args": mask.hide(c["args"])} for c in m.tool_calls]
    return m.model_copy(update=update)


def _clean(r):
    """Same tidy-up for either provider: plain punctuation, real server addresses back, usage counted."""
    if isinstance(r.content, str):
        r.content = mask.show(r.content.translate(PLAIN).replace(" ,", ",").replace("**", ""))
    for c in getattr(r, "tool_calls", None) or []:
        c["args"] = mask.show(c["args"])
    r.additional_kwargs = {}
    with _lock:
        USAGE["calls"] += 1
        USAGE["tokens"] += (r.usage_metadata or {}).get("total_tokens", 0)
    return r


def _ask_ollama(messages, tools, max_tokens):
    if _cool.get(("ollama", OLLAMA_MODEL), 0) > time.time():
        raise Unavailable("the local model failed a moment ago")
    try:
        m = ChatOllama(model=OLLAMA_MODEL, temperature=0, seed=42, num_predict=max_tokens, num_ctx=8192, reasoning=False,
                       client_kwargs={"timeout": OLLAMA_TIMEOUT_S})
        return _clean((m.bind_tools(tools) if tools else m).invoke(messages))
    except Exception as e:
        with _lock:
            USAGE["failures"] += 1
            _cool[("ollama", OLLAMA_MODEL)] = time.time() + 30
        print(f"livebot: Ollama model {OLLAMA_MODEL} failed ({type(e).__name__}: {str(e)[:160]}); answering by code")
        raise Unavailable("the local model did not answer") from e


def ask(messages, tools=None, max_tokens=600, models=None):
    """One call to the chat model. tools = LangChain tools it may choose from."""
    if OFF:
        raise Unavailable("AI is switched off")
    tries, messages = 0, [private(m) for m in messages]
    if PROVIDER != "groq":
        return _ask_ollama(messages, tools, max_tokens)
    for model, kw in models or MODELS:
        for key in api_keys():
            if key in _dead or _cool.get((key, model), 0) > time.time():
                continue
            tries += 1
            if tries > 8:
                raise Unavailable("too many attempts")
            try:
                m = ChatGroq(model=model, api_key=key, temperature=0, max_tokens=max_tokens, max_retries=0, timeout=25, **kw)
                r = (m.bind_tools(tools) if tools else m).invoke(messages)
                return _clean(r)
            except Exception as e:
                name = type(e).__name__
                with _lock:
                    USAGE["failures"] += 1
                    if "Authentication" in name or "PermissionDenied" in name:
                        _dead.add(key)
                    else:
                        _cool[(key, model)] = time.time() + (600 if "per day" in str(e) else 20 if "RateLimit" in name else 5)
    raise Unavailable("no model answered")
