"""Windows CBS log. Lines without a timestamp are continuations of the previous line.

Example: 2016-09-28 04:30:30, Info                  CBS    Starting TrustedInstaller initialization.
"""
import re

from logpulse.ingest.adapters import Adapter

ADAPTER = Adapter(
    name="windows",
    pattern=re.compile(r"^(?P<ts>\d{4}-\d{2}-\d{2} \d{2}:\d{2}:\d{2}), (?P<level>\w+)\s+(?P<component>\S+)\s+(?P<message>.*)$"),
    ts_format="%Y-%m-%d %H:%M:%S",
)
