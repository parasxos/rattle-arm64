# Undo keeps the new score

Start two sessions at 1. One request increments the first score as the
owner starts a migration. The old program finishes that request before the
new one takes over. The new program adds 100. What should undo do?

| Observation | Busy | Idle |
| --- | ---: | ---: |
| Before the request | 1 | 1 |
| New version active | [2] | [1] |
| After adding 100 | [102] | [1] |
| After undo | 102 | 1 |
| After one more add | 103 | 1 |

The [first version](../../keyed/demo/first.rt) stores a number. The
[second](../../keyed/demo/second.rt) stores a one element array.
[Counter.antt](Counter.antt) models those two shapes. For every starting
score that leaves room for both increments and the edit in a u64, the
kernel checks that undo unwraps the edited value. Restoring the old
snapshot would lose the 100.

## Match the observed run

From the checkout on Apple Silicon with macOS 26 or newer run

```sh
python3 -IB macos/live/migration/check.py "$(brew --prefix rattle-arm64)/libexec"
```

The check uses the [two-session test](../test_migration.py) with temporary
native programs and a temporary SQLite database. It reads the pre-swap
row while still available, collects both sessions' state snapshots and
counts completed requests between the fork and migration. These values
instantiate the type checked by the installed `antt-core`.

On 1 January 2027 the 0.4.2 kit on macOS 27.3 accepted the table above
and one completion. The root used no axioms. The kernel refused both a
second completion and a rollback to 2 with `TypeMismatch`.

The theorem covers the model. The link to the programs is an observed
execution. The Python harness checks the shapes and event order.
The kernel does not prove the parser, SQLite, host scheduling, machine
code or deduplication after a lost reply.
