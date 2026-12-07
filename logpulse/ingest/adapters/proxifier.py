"""Proxifier: `[MM.DD HH:MM:SS] program - message`. The timestamp has no year (we assume one and say so).

Example: [10.30 16:49:06] chrome.exe - proxy.cse.cuhk.edu.hk:5070 close, 0 bytes sent, ...
"""
import re

from logpulse.common.config import ASSUMED_YEAR
from logpulse.ingest.adapters import Adapter

ADAPTER = Adapter(
    name="proxifier",
    pattern=re.compile(r"^\[(?P<ts>\d{2}\.\d{2} \d{2}:\d{2}:\d{2})\] (?P<component>.+?) - (?P<message>.*)$"),
    ts_format="%m.%d %H:%M:%S",
    assumed_year=ASSUMED_YEAR,
)
