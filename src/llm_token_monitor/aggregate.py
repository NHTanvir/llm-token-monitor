"""Totals and rates from events: today, last hour, tokens per minute over a five-minute window, active sessions."""

from __future__ import annotations

import socket
import time
from dataclasses import asdict, dataclass, field
from typing import Any

from .mapping import UsageEvent, today_start

WINDOW = 300
SCHEMA = 1


@dataclass
class Row:
    tool: str
    model: str
    device: str = ""
    today_in: int = 0
    today_out: int = 0
    cache_read: int = 0
    cache_write: int = 0
    last_hour: int = 0
    tok_per_min: float = 0.0
    active_sessions: int = 0
    sessions: set[str] = field(default_factory=set, repr=False)

    def cache_pct(self) -> float:
        total = self.today_in + self.cache_read
        return 100.0 * self.cache_read / total if total else 0.0


def aggregate(events: list[UsageEvent], now: float | None = None) -> list[Row]:
    now = now if now is not None else time.time()
    day = today_start(now)
    rows: dict[tuple[str, str, str], Row] = {}
    for e in events:
        r = rows.setdefault((e.device, e.tool, e.model), Row(e.tool, e.model, e.device))
        if e.ts >= day:
            r.today_in += e.input
            r.today_out += e.output
            r.cache_read += e.cache_read
            r.cache_write += e.cache_write
        if e.ts >= now - 3600:
            r.last_hour += e.input + e.output
        if e.ts >= now - WINDOW:
            r.tok_per_min += (e.input + e.output) / (WINDOW / 60)
            if e.session:
                r.sessions.add(e.session)
    for r in rows.values():
        r.active_sessions = len(r.sessions)
        r.tok_per_min = round(r.tok_per_min, 1)
    return sorted(rows.values(), key=lambda r: r.today_in + r.today_out, reverse=True)


def row_dict(r: Row) -> dict[str, Any]:
    d = asdict(r)
    d.pop("sessions")
    return d


def snapshot(events: list[UsageEvent], device: str | None = None, now: float | None = None) -> dict[str, Any]:
    """The portable summary: names and numbers only, with no prompts, file contents, sessions or paths."""
    now = now if now is not None else time.time()
    rows = aggregate(events, now)
    by_tool: dict[str, dict[str, Any]] = {}
    for r in rows:
        t = by_tool.setdefault(
            r.tool,
            {
                "tool": r.tool,
                "today_in": 0,
                "today_out": 0,
                "cache_read": 0,
                "cache_write": 0,
                "last_hour": 0,
                "tok_per_min": 0.0,
                "active_sessions": 0,
            },
        )
        for k in ("today_in", "today_out", "cache_read", "cache_write", "last_hour", "tok_per_min", "active_sessions"):
            t[k] += getattr(r, k)
    totals = {
        k: sum(getattr(r, k) for r in rows) for k in ("today_in", "today_out", "cache_read", "cache_write", "last_hour")
    }
    return {
        "schema": SCHEMA,
        "device": device or socket.gethostname(),
        "generated": int(now),
        "totals": totals,
        "by_tool": list(by_tool.values()),
        "by_model": [{k: v for k, v in row_dict(r).items() if k != "device"} for r in rows],
        "rate_tok_per_min": round(sum(r.tok_per_min for r in rows), 1),
    }


def merge(snaps: list[dict[str, Any]]) -> list[Row]:
    """Rows from several devices' snapshots, each row keeping its device name."""
    out: list[Row] = []
    for s in snaps:
        for m in s.get("by_model", []):
            out.append(
                Row(
                    str(m.get("tool", "?")),
                    str(m.get("model", "?")),
                    str(s.get("device", "?")),
                    int(m.get("today_in", 0)),
                    int(m.get("today_out", 0)),
                    int(m.get("cache_read", 0)),
                    int(m.get("cache_write", 0)),
                    int(m.get("last_hour", 0)),
                    float(m.get("tok_per_min", 0.0)),
                    int(m.get("active_sessions", 0)),
                )
            )
    return sorted(out, key=lambda r: r.today_in + r.today_out, reverse=True)
