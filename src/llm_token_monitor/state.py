"""Per-file memory so each poll reads only what is new, and the monitor itself that owns the poll loop."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any

from . import mapping, readers
from .mapping import UsageEvent
from .spec import Spec


@dataclass
class FileState:
    inode: int
    size: int
    mtime: float
    offset: int = 0


class Monitor:
    def __init__(self, specs: list[Spec], device: str, since: float, platform: str | None = None) -> None:
        self.specs = specs
        self.device = device
        self.since = since
        self.platform = platform
        self.events: list[UsageEvent] = []
        self.files: dict[str, FileState] = {}
        self.seen: set[tuple[Any, ...]] = set()
        self.cum: dict[tuple[str, str], dict[str, int]] = {}
        self.matched = 0
        self.bytes_read = 0

    def poll(self) -> int:
        """Read what changed since the last poll. Returns the number of new events."""
        before = len(self.events)
        self.matched = 0
        for spec in self.specs:
            for path in spec.files(self.platform):
                self.matched += 1
                try:
                    st = path.stat()
                except OSError:
                    continue
                if st.st_mtime < self.since:
                    continue
                key = f"{spec.name}:{path}"
                fs = self.files.get(key)
                if fs and fs.inode == st.st_ino and fs.size == st.st_size and fs.mtime == st.st_mtime:
                    continue
                start = (
                    fs.offset
                    if (fs and spec.format == "jsonl" and fs.inode == st.st_ino and st.st_size >= fs.offset)
                    else 0
                )
                try:
                    if spec.format == "jsonl":
                        rows, end = readers.read_jsonl(path, start)
                        self.bytes_read += max(0, end - start)
                    elif spec.format == "json":
                        rows, end = readers.read_json(path, spec.rows_path), 0
                    else:
                        rows, end = readers.read_sqlite(path, spec.query or ""), 0
                except OSError:
                    continue
                self.files[key] = FileState(st.st_ino, st.st_size, st.st_mtime, end)
                for pos, row in rows:
                    self._add(spec, str(path), st.st_ino, pos, row)
        return len(self.events) - before

    def _add(self, spec: Spec, path: str, inode: int, pos: int, row: dict[str, Any]) -> None:
        e = mapping.raw_event(spec, row, self.device)
        if e is None:
            return
        k = mapping.dedupe_key(spec, row) or (spec.name, path, inode, pos)
        if k in self.seen:
            return
        self.seen.add(k)
        if spec.counters == "cumulative":
            ck = (spec.name, e.session or path)
            last = self.cum.get(ck)
            self.cum[ck] = {
                "input": e.input,
                "output": e.output,
                "cache_read": e.cache_read,
                "cache_write": e.cache_write,
            }
            e = mapping.to_delta(e, last)
        if e.ts >= self.since:
            self.events.append(e)
