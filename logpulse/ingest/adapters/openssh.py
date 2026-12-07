"""OpenSSH server (syslog). Timestamp has no year (we assume one and say so); no level.

Example: Dec 10 06:55:46 LabSZ sshd[24200]: reverse mapping checking getaddrinfo for ... failed - POSSIBLE BREAK-IN ATTEMPT!
"""
import re

from logpulse.common.config import ASSUMED_YEAR
from logpulse.ingest.adapters import Adapter

ADAPTER = Adapter(
    name="openssh",
    pattern=re.compile(r"^(?P<ts>\w{3}\s+\d{1,2} \d{2}:\d{2}:\d{2}) (?P<host>\S+) (?P<component>[^\[:]+)(?:\[(?P<pid>\d+)\])?: (?P<message>.*)$"),
    ts_format="%b %d %H:%M:%S",
    assumed_year=ASSUMED_YEAR,
)
