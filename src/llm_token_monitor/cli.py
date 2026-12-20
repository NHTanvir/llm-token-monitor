"""llm-token-monitor [--watch|--once] | snapshot --json | export --csv | --prom | adapters list|check"""

from __future__ import annotations

import argparse
import csv
import json
import socket
import sys
import time
from pathlib import Path
from typing import Any

from . import __version__, aggregate, mapping, remote, render
from .spec import Spec, load_specs
from .state import Monitor

EXIT_OK, EXIT_USAGE, EXIT_NO_DATA, EXIT_REMOTE = 0, 2, 3, 4


def esc(v: object) -> str:
    return str(v).replace("\\", "\\\\").replace('"', '\\"')


def prom(snaps: list[dict[str, Any]]) -> str:
    out = ["# TYPE llm_tokens_today gauge", "# TYPE llm_tokens_per_minute gauge"]
    for s in snaps:
        d = esc(s.get("device", "?"))
        for m in s.get("by_model", []):
            lab = f'device="{d}",tool="{esc(m["tool"])}",model="{esc(m["model"])}"'
            for kind, key in (
                ("input", "today_in"),
                ("output", "today_out"),
                ("cache_read", "cache_read"),
                ("cache_write", "cache_write"),
            ):
                out.append(f'llm_tokens_today{{{lab},kind="{kind}"}} {m.get(key, 0)}')
            out.append(f"llm_tokens_per_minute{{{lab}}} {m.get('tok_per_min', 0)}")
    return "\n".join(out) + "\n"


def check_spec(spec: Spec) -> str:
    files = spec.files()
    if not files:
        return "no files found on this machine (nothing to check)"
    m = Monitor([spec], "check", 0.0)
    m.poll()
    if not m.events:
        return f"{len(files)} file(s) found but no usage rows mapped: the spec's fields or filter do not match what is in them"
    e = m.events[0]
    return f"ok: {len(files)} file(s), {len(m.events)} event(s); sample model={e.model!r} in={e.input} out={e.output}"


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(
        prog="llm-token-monitor", description="Live token usage from the local records AI coding tools write."
    )
    p.add_argument("--version", action="version", version=__version__)
    p.add_argument("--watch", action="store_true", help="live view, redrawn every --interval seconds")
    p.add_argument("--once", action="store_true", help="print once and exit (the default when not on a terminal)")
    p.add_argument("--interval", type=float, default=2.0)
    p.add_argument("--since", help="back-fill from this date (YYYY-MM-DD); default: today")
    p.add_argument("--device", help="name for this machine (default: hostname)")
    p.add_argument("--hosts", help="comma list of SSH hosts that also run llm-token-monitor")
    p.add_argument("--merge-dir", type=Path, help="folder holding snapshot-<device>.json files from other machines")
    p.add_argument(
        "--adapters-dir", type=Path, help="extra adapter specs (default ~/.config/llm-token-monitor/adapters)"
    )
    p.add_argument("--prom", action="store_true", help="print Prometheus text for a textfile collector")
    sub = p.add_subparsers(dest="cmd")
    s = sub.add_parser("snapshot")
    s.add_argument("--json", action="store_true", default=True)
    s.add_argument("--write", type=Path, help="also write snapshot-<device>.json into this folder")
    e = sub.add_parser("export")
    e.add_argument("--csv", action="store_true", default=True)
    ad = sub.add_parser("adapters")
    ad.add_argument("what", choices=["list", "check"])
    a = p.parse_args(argv)

    specs, problems = load_specs(a.adapters_dir)
    for pr in problems:
        print(f"warning: {pr}", file=sys.stderr)
    device = a.device or socket.gethostname()

    if a.cmd == "adapters":
        for sp in specs:
            if a.what == "list":
                print(
                    f"{sp.name:<14} {sp.format:<7} {'checked ' + sp.checked if sp.checked else 'UNVERIFIED':<18} {len(sp.files())} file(s) here  [{sp.origin}]"
                )
            else:
                print(f"{sp.name}: {check_spec(sp)}")
        return EXIT_OK

    try:
        since = (
            time.mktime(time.strptime(a.since, "%Y-%m-%d"))
            if a.since
            else min(mapping.today_start(), time.time() - 3600)
        )
    except ValueError:
        print("error: --since wants YYYY-MM-DD", file=sys.stderr)
        return EXIT_USAGE
    mon = Monitor(specs, device, since)
    mon.poll()
    if mon.matched == 0 and not a.merge_dir and not a.hosts:
        print(
            "no adapter found any data: none of the tools' record files exist here. `llm-token-monitor adapters list` shows where each one looks.",
            file=sys.stderr,
        )
        return EXIT_NO_DATA

    if a.cmd == "export":
        w = csv.writer(sys.stdout, lineterminator="\n")
        w.writerow(
            ["ts", "tool", "device", "model", "input", "output", "cache_read", "cache_write", "session", "project"]
        )
        for ev in mon.events:
            w.writerow(
                [
                    int(ev.ts),
                    ev.tool,
                    ev.device,
                    ev.model,
                    ev.input,
                    ev.output,
                    ev.cache_read,
                    ev.cache_write,
                    ev.session,
                    ev.project,
                ]
            )
        return EXIT_OK

    local = aggregate.snapshot(mon.events, device)
    if a.cmd == "snapshot":
        if a.write:
            a.write.mkdir(parents=True, exist_ok=True)
            (a.write / f"snapshot-{device}.json").write_text(json.dumps(local), encoding="utf-8")
        print(json.dumps(local))
        return EXIT_OK

    code = EXIT_OK

    def gather() -> tuple[list[dict[str, Any]], str]:
        nonlocal code
        snaps = [aggregate.snapshot(mon.events, device)]
        notes = []
        for h in [x for x in (a.hosts or "").split(",") if x]:
            try:
                snaps.append(remote.fetch(h))
            except remote.RemoteError as error:
                notes.append(f"! {error}")
                code = EXIT_REMOTE
        if a.merge_dir:
            snaps.extend(d for d in remote.read_dir(a.merge_dir) if d.get("device") != device)
        return snaps, "\n".join(notes)

    if a.prom:
        snaps, _ = gather()
        sys.stdout.write(prom(snaps))
        return code

    watch = a.watch and not a.once
    color = render.use_color()
    while True:
        snaps, note = gather()
        rows = aggregate.merge(snaps)
        text = render.table(rows, [str(x["device"]) for x in snaps], color=color, note=note)
        if watch and color:
            sys.stdout.write("\x1b[H\x1b[2J")
        print(text, flush=True)
        if not watch:
            return code
        try:
            time.sleep(a.interval)
        except KeyboardInterrupt:
            return code
        mon.poll()


if __name__ == "__main__":
    raise SystemExit(main())
