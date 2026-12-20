"""Dotted-path lookup into parsed rows, shared by the specs and the mapper."""

from __future__ import annotations

from typing import Any


def get(obj: Any, path: str) -> Any:
    """`a.b.0.c`: dict keys and list indexes. Anything missing gives None."""
    cur = obj
    for part in path.split("."):
        if isinstance(cur, dict):
            cur = cur.get(part)
        elif isinstance(cur, list) and part.isdigit() and int(part) < len(cur):
            cur = cur[int(part)]
        else:
            return None
        if cur is None:
            return None
    return cur
