"""BGL (Blue Gene/L supercomputer). First field is the label: `-` = normal, anything else = alert type.

Example: - 1117838570 2005.06.03 R02-M1-N0-C:J12-U11 2005-06-03-15.42.50.675872 R02-M1-N0-C:J12-U11 RAS KERNEL INFO instruction cache parity error corrected
"""
import re

from logpulse.ingest.adapters import Adapter

ADAPTER = Adapter(
    name="bgl",
    pattern=re.compile(
        r"^(?P<label>\S+) (?P<epoch>\d+) (?P<date>\S+) (?P<node>\S+) "
        r"(?P<ts>\d{4}-\d{2}-\d{2}-\d{2}\.\d{2}\.\d{2}\.\d{6}) (?P<node2>\S+) (?P<type>\S+) "
        r"(?P<component>\S+) (?P<level>\S+) (?P<message>.*)$"
    ),
    ts_format="%Y-%m-%d-%H.%M.%S.%f",
)
