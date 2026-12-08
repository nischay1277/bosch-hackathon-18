"""Groq API keys from the repo's .env (from the second repo's explain.py). Only used when LIVEBOT_LLM=groq."""
import os
import re

from . import config


def load_env():
    path = config.ENV_FILE
    if path.exists():
        for line in path.read_text(encoding="utf-8-sig").splitlines():
            if "=" in line and not line.lstrip().startswith("#"):
                k, v = line.split("=", 1)
                os.environ.setdefault(k.strip(), v.strip().strip("\"'"))


def api_keys():
    load_env()
    found = re.findall(r"gsk_[A-Za-z0-9]+", os.environ.get("GROQ_API_KEYS", "") + " " + os.environ.get("GROQ_API_KEY", ""))
    return list(dict.fromkeys(found))
