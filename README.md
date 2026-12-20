# llm-token-monitor: a live token usage monitor for Claude Code, Codex, Gemini CLI and more, in your terminal

```
uvx llm-token-monitor --watch                       # live table, redrawn every 2 s
llm-token-monitor --once                            # print once (also what you get when piped)
llm-token-monitor snapshot --json                   # stable machine-readable summary
llm-token-monitor --hosts dev-box,gpu-1 --watch     # merge other machines over SSH
llm-token-monitor adapters list                     # where each tool is looked for, and which specs are unverified
```

- **Zero dependencies, runs where the agents run:** laptop, SSH session, headless server, Raspberry Pi, WSL. Standard library only (`tomllib`, `sqlite3`).
- **Adapters are data, not code.** Each tool is a small TOML spec (paths per OS, `jsonl | json | sqlite`, field mapping, dedupe keys, delta or cumulative counters). Add a tool with a file in `~/.config/llm-token-monitor/adapters/`, no release needed; see `docs/adapter-spec.md`.
- **Local records only.** It reads files the tools already write; SQLite is opened read-only; it never touches cookies, tokens or web endpoints.
- **Reads only what is new.** jsonl files are read from the last offset each poll; a rotated or truncated file is rescanned once and de-duplicated.
- **Multi-machine without a hub.** `--hosts` runs `ssh <host> llm-token-monitor snapshot --json` (only that command, host names validated, 10 s timeout); or each machine writes `snapshot --write DIR` into a folder you already sync and the others use `--merge-dir DIR`.
- **Scriptable:** `snapshot --json` (no prompts, sessions or paths in it), `export --csv`, `--prom` for a Prometheus textfile collector. `NO_COLOR` is respected; plain text when not on a terminal.

Exit codes: 0 ok, 2 usage, 3 no adapter found any data, 4 a remote host failed (the others are still shown).

## Limits

- Tokens only: no prices, costs, account limits or quota probes.
- Bundled specs: `claude-code`, `codex`, `gemini-cli`, `opencode`. Each one carries a `checked` date only after it was confirmed against a real file; a spec without one is shown as UNVERIFIED by `adapters list`, and `adapters check` tells you whether it maps on your machine.
- Not a transcript viewer; totals and rates only.

MIT licensed.
