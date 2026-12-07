"""One adapter per dataset: cuts the fixed header (time, component, level) off a raw line.

The adapter never parses the message with hand-written rules; Drain3 turns messages into templates.
In Phase 2 the Parser agent can propose a layout itself; these adapters are its known fallback.
"""
from __future__ import annotations

import importlib
import re
from dataclasses import dataclass
from datetime import datetime


@dataclass(frozen=True)
class Adapter:
    name: str
    pattern: re.Pattern       # named groups: ts, message; optional component, level, session, label
    ts_format: str            # strptime format of the ts group (without the year if assumed_year is set)
    assumed_year: int | None = None

    def split(self, line: str) -> dict | None:
        """Header fields + message as strings, or None if the line does not fit the layout."""
        m = self.pattern.match(line)
        return m.groupdict() if m else None

    def parse_ts(self, ts: str) -> datetime:
        if self.assumed_year is None:
            return datetime.strptime(ts, self.ts_format)
        return datetime.strptime(f"{self.assumed_year} {ts}", "%Y " + self.ts_format)


def get_adapter(dataset: str) -> Adapter:
    try:
        module = importlib.import_module(f"logpulse.ingest.adapters.{dataset}")
    except ModuleNotFoundError:
        raise SystemExit(f"No adapter for '{dataset}' yet (adapters for all 6 come in Phase 1).")
    return module.ADAPTER
