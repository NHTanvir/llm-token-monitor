# Adapter spec

One TOML file per tool, in `~/.config/llm-token-monitor/adapters/` (a file with a bundled name replaces it).

```toml
name = "raven"                                  # tool name shown in the table
format = "jsonl"                                # jsonl | json | sqlite
paths.linux = ["~/.raven/telemetry/usage-*.jsonl"]   # also paths.macos / paths.windows; ~ and $VARS are expanded, ** works
filter = { type = "assistant" }                 # keep rows where each dotted path equals the value
dedupe = ["message.id", "requestId"]            # a row seen before with these values is ignored
counters = "delta"                              # or "cumulative": the file holds running totals
rows_path = "messages"                          # json only: the list inside the file
query = "select ..."                            # sqlite only; the file is opened read-only
checked = "2026-12-14"                          # the date you confirmed the fields against a real file

[fields]                                        # dotted paths; ts, input and output are required
ts = "timestamp"
model = "message.model"
input = "message.usage.input_tokens"
output = "message.usage.output_tokens"
cache_read = "message.usage.cache_read_input_tokens"
cache_write = "message.usage.cache_creation_input_tokens"
session = "sessionId"
project = "cwd"

[defaults]                                      # used when a field path gives nothing
model = "raven"
```

`llm-token-monitor adapters check` runs each spec on this machine and says whether the fields mapped.
