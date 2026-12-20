"""The live table: ANSI redraw on a terminal, plain text when piped, NO_COLOR respected, fewer columns on a narrow screen."""

from __future__ import annotations

import os
import shutil
import sys
import time

from .aggregate import Row

RESET, BOLD, DIM = "\x1b[0m", "\x1b[1m", "\x1b[2m"


def human(n: float) -> str:
    n = float(n)
    for unit, div in (("B", 1e9), ("M", 1e6), ("k", 1e3)):
        if abs(n) >= div:
            return f"{n / div:.1f}{unit}"
    return f"{int(n)}"


def use_color(stream: object = None) -> bool:
    s = stream or sys.stdout
    return bool(getattr(s, "isatty", lambda: False)()) and "NO_COLOR" not in os.environ


def table(rows: list[Row], devices: list[str], width: int | None = None, color: bool = False, note: str = "") -> str:
    width = width or shutil.get_terminal_size((100, 24)).columns
    multi = len(devices) > 1
    cols = ["tool", "model", "today_in", "today_out", "cache%", "last_hour", "tok/min", "sessions"]
    if multi:
        cols.insert(0, "device")
    if width < 90:
        cols = [c for c in cols if c not in ("cache%", "last_hour")]
    if width < 64:
        cols = [c for c in cols if c not in ("model", "sessions")]

    def cell(r: Row, c: str) -> str:
        return {
            "device": r.device,
            "tool": r.tool,
            "model": r.model[:28],
            "today_in": human(r.today_in),
            "today_out": human(r.today_out),
            "cache%": f"{r.cache_pct():.0f}%",
            "last_hour": human(r.last_hour),
            "tok/min": human(r.tok_per_min),
            "sessions": str(r.active_sessions),
        }[c]

    body = [[cell(r, c) for c in cols] for r in rows]
    w = [max(len(c), *(len(b[i]) for b in body)) if body else len(c) for i, c in enumerate(cols)]
    head = "  ".join(c.ljust(w[i]) if i < 2 + multi else c.rjust(w[i]) for i, c in enumerate(cols))
    lines = [
        f"{BOLD if color else ''}llm-token-monitor  {time.strftime('%H:%M:%S')}  devices: {', '.join(devices) or '-'}{RESET if color else ''}",
        f"{DIM if color else ''}{head}{RESET if color else ''}",
    ]
    for b in body:
        lines.append("  ".join(v.ljust(w[i]) if i < 2 + multi else v.rjust(w[i]) for i, v in enumerate(b)))
    if not body:
        lines.append("(no usage today)")
    if note:
        lines.append(note)
    return "\n".join(lines)
