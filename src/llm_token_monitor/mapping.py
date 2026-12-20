"""A raw row becomes a UsageEvent: field paths from the spec, timestamps normalised, counters made into deltas."""

from __future__ import annotations

import time
from dataclasses import dataclass
from datetime import datetime
from typing import Any

from .paths import get
from .spec import Spec


@dataclass
class UsageEvent:
    tool: str
    device: str
    ts: float
    model: str
    input: int
    output: int
    cache_read: int
    cache_write: int
    session: str
    project: str


def parse_ts(v: Any) -> float | None:
    if isinstance(v, bool):
        return None
    if isinstance(v, (int, float)):
        return v / 1000 if v > 1e12 else float(v)
    if isinstance(v, str):
        try:
            return datetime.fromisoformat(v.replace("Z", "+00:00")).timestamp()
        except ValueError:
            return None
    return None


def num(v: Any) -> int:
    return int(v) if isinstance(v, (int, float)) and not isinstance(v, bool) else 0


def matches_filter(spec: Spec, row: dict[str, Any]) -> bool:
    return all(get(row, p) == want for p, want in spec.filter.items())


def dedupe_key(spec: Spec, row: dict[str, Any]) -> tuple[Any, ...] | None:
    vals = [get(row, p) for p in spec.dedupe]
    return (spec.name, *vals) if spec.dedupe and any(v is not None for v in vals) else None


def raw_event(spec: Spec, row: dict[str, Any], device: str) -> UsageEvent | None:
    """The row as the spec reads it, with counters as found (not yet deltas). None when it is not a usage row."""
    if not matches_filter(spec, row):
        return None
    ts = parse_ts(get(row, spec.fields["ts"]))
    if ts is None:
        return None
    vals = {
        k: get(row, spec.fields[k]) if k in spec.fields else None
        for k in ("input", "output", "cache_read", "cache_write")
    }
    if vals["input"] is None and vals["output"] is None:
        return None
    text = {k: get(row, spec.fields[k]) if k in spec.fields else None for k in ("model", "session", "project")}
    return UsageEvent(
        spec.name,
        device,
        ts,
        str(text["model"] or spec.defaults.get("model", "unknown")),
        num(vals["input"]),
        num(vals["output"]),
        num(vals["cache_read"]),
        num(vals["cache_write"]),
        str(text["session"] or spec.defaults.get("session", "")),
        str(text["project"] or spec.defaults.get("project", "")),
    )


def to_delta(e: UsageEvent, last: dict[str, int] | None) -> UsageEvent:
    """Cumulative counters minus the previous values; a counter that went down was reset, so its value is the delta."""
    cur = {"input": e.input, "output": e.output, "cache_read": e.cache_read, "cache_write": e.cache_write}
    prev = last or {}
    d = {k: (v - prev[k] if k in prev and v >= prev[k] else v) for k, v in cur.items()}
    return UsageEvent(
        e.tool,
        e.device,
        e.ts,
        e.model,
        d["input"],
        d["output"],
        d["cache_read"],
        d["cache_write"],
        e.session,
        e.project,
    )


def today_start(now: float | None = None) -> float:
    t = time.localtime(now if now is not None else time.time())
    return time.mktime((t.tm_year, t.tm_mon, t.tm_mday, 0, 0, 0, 0, 0, -1))
