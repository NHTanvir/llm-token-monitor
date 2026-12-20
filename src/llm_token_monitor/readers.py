"""Rows out of files: jsonl read incrementally by offset, json whole, sqlite opened read-only."""

from __future__ import annotations

import json
import sqlite3
from pathlib import Path
from typing import Any

from .paths import get


def read_jsonl(path: Path, offset: int) -> tuple[list[tuple[int, dict[str, Any]]], int]:
    """New complete lines from `offset`: (line start offset, row) pairs and the next offset. A half-written last line waits for the next poll."""
    rows: list[tuple[int, dict[str, Any]]] = []
    pos = offset
    with path.open("rb") as f:
        f.seek(offset)
        data = f.read()
    consumed = 0
    for line in data.splitlines(keepends=True):
        if not line.endswith(b"\n"):
            break
        start = pos + consumed
        consumed += len(line)
        try:
            row = json.loads(line)
        except (json.JSONDecodeError, UnicodeDecodeError):
            continue
        if isinstance(row, dict):
            rows.append((start, row))
    return rows, pos + consumed


def read_json(path: Path, rows_path: str | None) -> list[tuple[int, dict[str, Any]]]:
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (json.JSONDecodeError, OSError, UnicodeDecodeError):
        return []
    if rows_path:
        data = get(data, rows_path)
    items = data if isinstance(data, list) else [data]
    return [(i, r) for i, r in enumerate(items) if isinstance(r, dict)]


def read_sqlite(path: Path, query: str) -> list[tuple[int, dict[str, Any]]]:
    """Opened with a read-only URI and query_only, so a spec can never write to a tool's database."""
    uri = f"file:{path.as_posix()}?mode=ro"
    try:
        conn = sqlite3.connect(uri, uri=True, timeout=2)
    except sqlite3.Error:
        return []
    try:
        conn.execute("PRAGMA query_only=ON")
        conn.row_factory = sqlite3.Row
        out: list[tuple[int, dict[str, Any]]] = []
        for i, r in enumerate(conn.execute(query)):
            row = dict(r)
            for k, v in row.items():
                if isinstance(v, str) and v[:1] in "{[":
                    try:
                        row[k] = json.loads(v)
                    except json.JSONDecodeError:
                        pass
            out.append((i, row))
        return out
    except sqlite3.Error:
        return []
    finally:
        conn.close()
