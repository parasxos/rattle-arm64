# Stateful local development

Run trusted deterministic programs on an Apple Silicon Mac. Each action starts a
new executable. The host keeps the JSON value returned by the last successful
action. It does not preserve process memory, threads, files or sockets.
There is no sandbox. Builds and runs have no proof of correctness.

From the checkout root, create a score keeper. Point `PREFIX` at a local
[bootstrap installation](../bootstrap/README.md).

```sh
tool="$PWD/macos/live.py"
python3 "$tool" new game
cd game
python3 "$tool" watch --native "$PREFIX" main.rt
```

With a local Linux ARM64 Docker image containing this checkout's compiler,
replace `--native "$PREFIX"` with `--image MY_IMAGE`. For a compiler on a
different machine, use [cross.py](../README.md) to prepare assembly and run
`python3 "$tool" build program.s`. A native build can take `--cache DIR` outside
the project. `load ./program` accepts a trusted executable directly. On ARM64
Linux, `--native` takes a prefix whose `bin/rattle-bootstrap` is a Linux compiler
and runs the programs as that compiler writes them.

Open a second terminal in the checkout root.

```sh
tool="$PWD/macos/live.py"
cd game
python3 "$tool" send win
python3 "$tool" status --show-state
```

The score should be 10. Change `AWARD` in `main.rt` to 20 and save. Wait for
`activated`, then send `win` again. The score should be 30. Run
`python3 "$tool" undo` to restore the previous program while keeping 30.
Another win now adds 10. Stop watching with Ctrl-C.

See [live page tap timings](pauses/README.md) for what happens to a
button press during a schema change, including the slowest state size.

## What runs

* The first argument is `migrate` or the action name. Further words from
  `send` follow as separate arguments. The program reads one line of JSON
  from standard input and writes one JSON value to standard output.
* A first migration receives `null`. Later migrations receive the last state,
  including when undo runs the older code. Handle each supported shape or
  return a nonzero status to decline it.
* Invalid JSON, timeouts, a failed build or a refused migration leave the
  previous version and state intact. The default action limit is 5 seconds.
  The state limit is 1 MiB of normalized JSON. The build limit is 600 seconds.
* `watch` builds after two matching scans of the root and local `.rt`, `.rs`
  and `.crates` files. An assembly project watches its input file. The tool
  checks the digest again after compilation. A failed edit waits for another
  change. Restart the watcher after changing the compiler or external library.
* `.rattle-live.sqlite` stores executables, states, proposals and event history.
  Eight active revisions per session are retained. The database is local,
  private and unencrypted. Use only a trusted database. SQLite commits code
  and state together. A lost response after commit can leave an action applied.
  Check the state before repeating an action. External effects cannot be undone.

## Compare an edit before deciding

Use a distinct editor name for each stream of proposed changes. Separate
worktrees can share one database with `--db /absolute/path/to/state.sqlite`.
Keep the source directories separate. The tool does not merge files.

```sh
python3 "$tool" --editor alice load ./new-program
python3 "$tool" pending
python3 "$tool" trial TICKET win
python3 "$tool" approve TICKET
```

Replace `TICKET` with the exact proposal ID. Alternatively use `reject TICKET`.
The newest successful proposal replaces that editor's previous proposal in
this session. With `--editor NAME`, `build`, `watch` and `load` only stage.
Without an editor name, these commands directly activate trusted local builds.

Staging runs the candidate's migration before approval. A trial runs both
executables concurrently with the same arguments and the same JSON input.
It compares normalized output and commits neither result. For a changed
schema, `trial --migrated TICKET win` passes the migrated input to the
candidate. The result reports whether the two inputs were identical. A
failed trial reports an error. Approval checks that the current version and
state still match the proposal. If they changed, stage again.

## Sessions and events

```sh
python3 "$tool" fork alternate
python3 "$tool" --session alternate load ./new-program
python3 "$tool" --session alternate send win
python3 "$tool" --session alternate undo
python3 "$tool" --session alternate trace
python3 "$tool" status
```

Fork copies the current executable and state. Each session has its own
activation history, proposals and rollback. Actions commit in sequence.
`trace --after N` returns up to 100 committed events after sequence N, with
timestamps and version information. CLI build failures appear in the event
stream. Traces omit state, arguments and program output. The local owner's
`status --show-state` requests private data explicitly.

The Python function `editor_request` in [live.py](../live.py) supports
`status`, `trace`, `pending`, `trial` and staging a trusted executable.
Approval and rejection remain with the local owner. This API limits commands.
It cannot restrict a caller that can run arbitrary code or edit the database.

## Change a schema across sessions

See [Undo keeps the new score](migration/README.md) to replay the
two-session example against its AnTT model.

In a checkout, the local owner can load a trusted executable into several
existing sessions in one SQLite transaction. Save the returned events for
rollback. For example, with sessions named `busy` and `idle` in the same file,
run this from the checkout root in Python.

```python
from macos import live

db = ".rattle-live.sqlite"
changes = live.migrate_sessions(db, ["busy", "idle"], "./next")
# Continue sending actions to either session. To go back later, use
live.undo_migration(db, changes)
```

The migration waits for a running action to commit or fail. It holds the
database write lock while each program converts its session's current state.
Other writers may time out after 30 seconds. Each conversion has a separate
timeout of five seconds by default. Undo asks each previous program to convert
the latest state back. A refused conversion in either direction leaves every
session and its history unchanged. Undo also refuses a different activation
in any selected session. The events contain version IDs local to this database.

Run the [migration test](test_migration.py) with a native bootstrap installation.

```sh
RATTLE_LIVE_NATIVE="$PREFIX" python3 -B macos/live/test_migration.py
```

The test holds a native request open until SQLite sees the migration attempt.
It checks that one addition commits before the busy session changes from
`2` to `[2]` and the idle session from `1` to `[1]`. Another addition gives
`[102]`. Undo keeps `102` and the next addition gives `103`. The check covers
a single submitted request. Retrying a request after losing its response
can still apply the action twice.

## Check the implementation

Run `python3 -B macos/test_live.py -v` from the checkout root. Tests compile
C fixtures, exercise crash recovery and on Apple Silicon link a handwritten
assembly probe through the Darwin gate. An optional Rust test checks the score
logic with a Rust entry point. To compile and run the actual Rattle scaffold,
set `RATTLE_LIVE_NATIVE` to a bootstrap prefix or `RATTLE_LIVE_IMAGE` to a
local Linux ARM64 image before testing.

## Start locally without a compiler bootstrap

On Apple Silicon, Python 3 and the Xcode command line tools suffice for a
smaller example. The [direct LLVM translator](../llvm/README.md) compiles
one Rust-dialect Rattle `fn evaluate(x: u32) -> u32` at O3. A C host adapter
passes in the score and handles the JSON protocol. It supports the two
schemas below, with no arbitrary state or action definitions. For those,
use the bootstrap example at the top. No Rust compiler or container is used
for this mode.

Start in the checkout root. Keep the watcher running.

```sh
python3 -B macos/live.py new --llvm counter
python3 -B macos/live.py watch --llvm counter/main.rt
```

From a second terminal in the same checkout root, advance once.

```sh
python3 -B macos/live.py send step
python3 -B macos/live.py status --show-state
```

Expect 10. Change `10u32` to `7u32` in `counter/main.rt`. After the activation
event, send another step and expect 17. Replace the contents of
`counter/main.state.json` with `{"schema":"score"}`. The watcher activates
the new schema with `{"score":17}`. Send another step. Stop the watcher
with Ctrl+C and run `python3 -B macos/live.py undo` to convert the current
value back to the original `{"schema":"u32"}` format, the number 24.
The adapter accepts scalar and score records in both directions. It refuses
any value outside the unsigned 32-bit range. The step function itself uses
wrapping arithmetic. Use `send reset` to return to zero.

For a proposed change, stop the watcher before editing and use
`python3 -B macos/live.py --editor dev build --llvm counter/main.rt`.
The same ticket, trial, approval, fork and trace commands apply to this
backend. Run `python3 -B macos/live/test_step.py -v` for the two complete
native tests, including a rejected edit and a crash inside an undo transaction.
