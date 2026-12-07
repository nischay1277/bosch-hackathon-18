"""Stream log lines straight out of the BGSW archives (.zip / .tar.gz). Nothing is extracted to disk."""
from __future__ import annotations

import tarfile
import zipfile
import zlib
from collections.abc import Iterator

from logpulse.common.config import DatasetSource

# A partial download (our Windows.tar.gz) ends with one of these.
TRUNCATION_ERRORS = (EOFError, tarfile.ReadError, zlib.error)


class LineReader:
    """Yields (line_no, text). line_no starts at 1 and matches the raw log file.

    After iterating: `lines_read` is the count, `truncated` says whether the archive ended early.
    """

    def __init__(self, source: DatasetSource, max_lines: int | None = None):
        self.source = source
        limits = [n for n in (max_lines, source.max_lines) if n]
        self.max_lines = min(limits) if limits else None
        self.lines_read = 0
        self.truncated = False

    def __iter__(self) -> Iterator[tuple[int, str]]:
        try:
            for raw in self._raw_lines():
                self.lines_read += 1
                text = raw.decode("utf-8", errors="replace").rstrip("\r\n")
                if self.lines_read == 1:
                    text = text.lstrip("﻿")  # Windows.log starts with a byte-order mark
                yield self.lines_read, text
                if self.max_lines and self.lines_read >= self.max_lines:
                    return
        except TRUNCATION_ERRORS:
            self.truncated = True

    def _raw_lines(self) -> Iterator[bytes]:
        path = self.source.path
        if path.suffix == ".zip":
            with zipfile.ZipFile(path) as zf, zf.open(self.source.member) as f:
                yield from f
            return
        with tarfile.open(path, mode="r|gz") as tf:  # streaming mode: reads forward only
            for member in tf:
                if member.isfile() and member.name.rsplit("/", 1)[-1] == self.source.member:
                    yield from tf.extractfile(member)
                    return
        raise FileNotFoundError(f"{self.source.member} not found in {path.name}")
