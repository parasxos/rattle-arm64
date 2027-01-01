# Local MCP tools

Start with an existing [live project](README.md). Stage a trusted executable
with `python3 macos/live.py --db /absolute/path/state.sqlite --editor alice load ./program`.
The local owner runs this command. For a stdio client, use `python3` as the
executable with the following arguments, replacing both absolute paths.

```json
[
  "-B",
  "/absolute/path/to/checkout/macos/live/mcp.py",
  "--db", "/absolute/path/state.sqlite",
  "--session", "main",
  "--editor", "alice"
]
```

The service reads newline-delimited JSON-RPC on standard input and writes
replies on standard output. It opens no listener. Send `initialize`, then
`notifications/initialized`, then `tools/list` or `tools/call`. Each message is
limited to 64 KiB. Results are JSON in a text content block.

| Tool | Arguments | Result |
| --- | --- | --- |
| `live_status` | None | Active version and source digest |
| `live_pending` | None | This editor's staged proposals in the chosen session |
| `live_trace` | Optional integer `after` | Up to 100 visible committed events |
| `live_trial` | `ticket`, `action`, optional string array `words` and boolean `migrated` | Whether the two outputs match and both inputs were identical |

For example, after initialization and staging, send one line with the exact
ticket from `live_pending`.

```json
{"jsonrpc":"2.0","id":4,"method":"tools/call","params":{"name":"live_trial","arguments":{"ticket":"0123456789abcdef01234567","action":"win"}}}
```

Only the owner CLI can accept or reject a proposal through this interface.
The client cannot change its database, session or editor, supply executable
paths, send live actions, or request private state. A trial does run both
trusted programs with client-supplied arguments and records a trace event.
Use deterministic programs that cannot perform external actions. Even a match
or refusal can reveal information about state. This is a local development
tool with no sandbox or authentication. Give each editor a separate process.

Run `python3 -B macos/live/test_mcp.py -v` for stdio tests covering startup,
tool discovery, real trial calls, invalid requests, identity checks and private
output suppression.

## Propose a shared edit with the kit preview

Use a trusted standalone program, one .rt file in its own directory. The owner
starts it once, without a watcher. The following commands use the [local
preview](../package/dev/PREVIEW.md).

```sh
rattle-live new counter
cd counter
rattle-live --confine build --native "$(rattle-live --prefix)" main.rt
rattle-live mcp --db "$PWD/.rattle-live.sqlite" --editor alice --source "$PWD/main.rt"
```

Start a separate process with the same paths and another name for Bob. Use
absolute paths in your client. Without `--source` only the four original
tools are available. From a checkout, give mcp.py `--native PREFIX` as well.

| Tool | Arguments | Result |
| --- | --- | --- |
| `live_watch` | None | Poll the active source and claims by editor and line |
| `live_claim` | One-based `line`, exact `original` and `replacement` without newlines | Reserve or revise this line, or report its conflicting editor |
| `live_diff` | None | Unified diff of all shared claims |
| `live_build` | None | Stage all claims together under your name if you have a claim |
| `live_compare` | Your `ticket` and `actions`, up to 16 names | Independent trial matches from the same saved state |
| `live_undo` | `line` | Remove your claim only |

For example, after initialization Alice can send

```json
{"jsonrpc":"2.0","id":2,"method":"tools/call","params":{"name":"live_claim","arguments":{"line":5,"original":"const AWARD: u64 = 10;","replacement":"const AWARD: u64 = 7;"}}}
```

Review the combined diff, build and use `live_trial` on the ticket with
action `win`. Cancel a pending build with `notifications/cancelled` and its
`requestId`. Compilation may finish. Cancellation before the staging check
discards the result. Check `live_pending` after a lost reply. Reopen with the
same editor name to resume or withdraw saved claims. Undo leaves previously
issued tickets intact.

Only the owner can run `rattle-live approve TICKET`, `reject TICKET` or
`undo`. Review the precise ticket and its candidate digest. A later edit
does not change that ticket. Source files stay untouched. Keep a copy of
the reviewed diff to apply yourself before starting another editing session
on the activated version.

Everyone in this editing session can read shared edits and source context.
Trust all editors. The compiler runs without confinement or proof checks.
Staging a build runs migration and enables confinement for this database,
including future actions. This does not sandbox compilation.
