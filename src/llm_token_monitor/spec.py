"""Adapter specs: one TOML file describes where a tool writes its records and how to read tokens from them."""

from __future__ import annotations

import glob
import os
import sys
import tomllib
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

FORMATS = ("jsonl", "json", "sqlite")
FIELDS = ("ts", "model", "input", "output", "cache_read", "cache_write", "session", "project")
KNOWN = {
    "name",
    "paths",
    "format",
    "filter",
    "fields",
    "defaults",
    "dedupe",
    "counters",
    "checked",
    "rows_path",
    "query",
    "note",
}


class SpecError(ValueError):
    pass


@dataclass
class Spec:
    name: str
    paths: dict[str, list[str]]
    format: str
    fields: dict[str, str]
    filter: dict[str, Any] = field(default_factory=dict)
    defaults: dict[str, str] = field(default_factory=dict)
    dedupe: list[str] = field(default_factory=list)
    counters: str = "delta"
    checked: str | None = None
    rows_path: str | None = None
    query: str | None = None
    origin: str = "bundled"

    def files(self, platform: str | None = None) -> list[Path]:
        key = {"linux": "linux", "darwin": "macos", "win32": "windows"}.get(platform or sys.platform, "linux")
        out: list[Path] = []
        for pat in self.paths.get(key, []):
            expanded = os.path.expandvars(os.path.expanduser(pat))
            out.extend(Path(p) for p in glob.glob(expanded, recursive=True) if os.path.isfile(p))
        return sorted(set(out))


def parse(text: str, origin: str = "spec") -> Spec:
    try:
        raw = tomllib.loads(text)
    except tomllib.TOMLDecodeError as error:
        raise SpecError(f"{origin}: not valid TOML ({error})") from error
    errors: list[str] = []
    for k in raw:
        if k not in KNOWN:
            errors.append(f'unknown key "{k}"')
    name = raw.get("name")
    if not isinstance(name, str) or not name:
        errors.append('missing "name"')
    paths = raw.get("paths")
    if not isinstance(paths, dict) or not any(isinstance(v, list) and v for v in paths.values()):
        errors.append('missing "paths" (paths.linux, paths.macos or paths.windows, each a list of globs)')
    fmt = raw.get("format")
    if fmt not in FORMATS:
        errors.append(f'"format" must be one of {", ".join(FORMATS)}')
    if fmt == "sqlite" and not raw.get("query"):
        errors.append('a sqlite spec needs a "query"')
    fields = raw.get("fields")
    if not isinstance(fields, dict):
        errors.append('missing "fields"')
        fields = {}
    for k in fields:
        if k not in FIELDS:
            errors.append(f'unknown field "{k}" (known: {", ".join(FIELDS)})')
    for needed in ("ts", "input", "output"):
        if needed not in fields:
            errors.append(f"fields.{needed} is missing")
    if raw.get("counters", "delta") not in ("delta", "cumulative"):
        errors.append('"counters" must be "delta" or "cumulative"')
    if errors or not isinstance(name, str) or not isinstance(paths, dict) or not isinstance(fmt, str):
        raise SpecError(f"{origin}: " + "; ".join(errors))
    return Spec(
        name=name,
        paths={k: list(v) for k, v in paths.items()},
        format=fmt,
        fields=dict(fields),
        filter=dict(raw.get("filter", {})),
        defaults=dict(raw.get("defaults", {})),
        dedupe=list(raw.get("dedupe", [])),
        counters=raw.get("counters", "delta"),
        checked=raw.get("checked"),
        rows_path=raw.get("rows_path"),
        query=raw.get("query"),
        origin=origin,
    )


def load_specs(user_dir: Path | None = None) -> tuple[list[Spec], list[str]]:
    """Bundled specs, then every *.toml in the user's adapters folder (same name replaces). Returns specs and problems."""
    by_name: dict[str, Spec] = {}
    problems: list[str] = []
    dirs = [Path(__file__).parent / "adapters"]
    dirs.append(
        user_dir
        or Path(os.environ.get("XDG_CONFIG_HOME") or Path.home() / ".config") / "llm-token-monitor" / "adapters"
    )
    for d in dirs:
        if not d.is_dir():
            continue
        for f in sorted(d.glob("*.toml")):
            try:
                s = parse(f.read_text(encoding="utf-8"), f.name)
                s.origin = "bundled" if d == dirs[0] else str(f)
                by_name[s.name] = s
            except (SpecError, OSError) as error:
                problems.append(str(error))
    return list(by_name.values()), problems
