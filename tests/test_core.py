import json
import sqlite3
import time

import pytest

from llm_token_monitor import mapping, remote
from llm_token_monitor.aggregate import snapshot
from llm_token_monitor.spec import SpecError, parse
from llm_token_monitor.state import Monitor

SPEC = """
name = "t"
format = "jsonl"
dedupe = ["id"]
[paths]
linux = ["{dir}/*.jsonl"]
[fields]
ts = "ts"
model = "m"
input = "u.in"
output = "u.out"
session = "s"
"""


def mk(tmp_path, extra=""):
    return parse(SPEC.replace("{dir}", str(tmp_path)) + extra, "t")


def line(i, ts=None, **kw):
    return (
        json.dumps({"id": i, "ts": ts or 1_800_000_000.0, "m": "mm", "u": {"in": 10, "out": 5}, "s": "s1", **kw}) + "\n"
    )


def test_spec_validation_names_missing_field():
    with pytest.raises(SpecError, match="fields.output"):
        parse('name = "x"\nformat = "jsonl"\n[paths]\nlinux = ["a"]\n[fields]\nts = "t"\ninput = "i"\n')


def test_incremental_poll_reads_only_new_bytes_and_dedupes(tmp_path):
    f = tmp_path / "a.jsonl"
    f.write_text(line(1) + line(2))
    m = Monitor([mk(tmp_path)], "d", 0.0, platform="linux")
    assert m.poll() == 2
    first = m.bytes_read
    l3 = line(3)
    with f.open("a") as fh:
        fh.write(l3 + l3)
    assert m.poll() == 1 and m.bytes_read - first == len(l3) * 2


def test_partial_last_line_waits(tmp_path):
    f = tmp_path / "a.jsonl"
    f.write_text(line(1) + line(2)[:20])
    m = Monitor([mk(tmp_path)], "d", 0.0, platform="linux")
    assert m.poll() == 1
    f.write_text(line(1) + line(2))
    assert m.poll() == 1


def test_truncated_file_rescanned_without_double_count(tmp_path):
    f = tmp_path / "a.jsonl"
    f.write_text(line(1) + line(2))
    m = Monitor([mk(tmp_path)], "d", 0.0, platform="linux")
    m.poll()
    f.write_text(line(1))
    time.sleep(0.01)
    m.poll()
    assert len(m.events) == 2


def test_cumulative_counters_become_deltas(tmp_path):
    (tmp_path / "a.jsonl").write_text(
        "".join(
            json.dumps({"id": i, "ts": time.time(), "m": "m", "u": {"in": t, "out": t // 2}, "s": "x"}) + "\n"
            for i, t in enumerate([100, 250, 400, 30], 1)
        )
    )
    m = Monitor(
        [mk(tmp_path, '\ncounters = "cumulative"\n'.replace("\n[", "["))]
        if False
        else [
            parse(
                SPEC.replace("{dir}", str(tmp_path)).replace(
                    'dedupe = ["id"]', 'dedupe = ["id"]\ncounters = "cumulative"'
                ),
                "t",
            )
        ],
        "d",
        0.0,
        platform="linux",
    )
    m.poll()
    assert [e.input for e in sorted(m.events, key=lambda e: e.ts)] == [100, 150, 150, 30]


def test_sqlite_reader_is_read_only(tmp_path):
    db = tmp_path / "x.db"
    c = sqlite3.connect(db)
    c.execute("create table u (id integer, ts real, i int, o int)")
    c.execute("insert into u values (1, ?, 7, 3)", (time.time(),))
    c.commit()
    c.close()
    from llm_token_monitor.readers import read_sqlite

    assert len(read_sqlite(db, "select * from u")) == 1
    assert read_sqlite(db, "delete from u") == []
    assert sqlite3.connect(db).execute("select count(*) from u").fetchone()[0] == 1


def test_ssh_argv_is_validated_and_has_no_shell():
    assert remote.ssh_argv("dev-box")[-3:] == ["llm-token-monitor", "snapshot", "--json"]
    for bad in ("a;rm -rf /", "-oProxyCommand=x", "a b", "$(x)"):
        with pytest.raises(remote.RemoteError):
            remote.ssh_argv(bad)


def test_snapshot_has_no_prompts_sessions_or_paths(tmp_path):
    (tmp_path / "a.jsonl").write_text(line(1, project="/home/me/secret"))
    m = Monitor([mk(tmp_path)], "d", 0.0, platform="linux")
    m.poll()
    s = json.dumps(snapshot(m.events, "d"))
    assert "/home/me" not in s and "s1" not in s and "secret" not in s


def test_today_start_before_now():
    assert mapping.today_start() <= time.time()
