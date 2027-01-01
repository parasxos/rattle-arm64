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
[Schema.antt](Schema.antt) admits these two JSON shapes after decoding.
[check.py](check.py) reads the output expressions for `add` and `migrate`
from both programs. It translates the format strings and increments into
four functions in a temporary AnTT module named `Observed`.

[Counter.antt](Counter.antt) proves that for every starting score from
0 through 18446744073709551513 the three additions fit in a u64. The
inverse returns the edited score, the resumed request adds one more
and the idle session keeps its score. Restoring the old snapshot would
lose the 100.

## Match the observed run

From the checkout on Apple Silicon with macOS 26 or newer run

```sh
python3 -IB macos/live/migration/check.py "$(brew --prefix rattle-arm64)/libexec"
```

The [two-session test](../test_migration.py) builds both programs, holds
a request open until migration reaches SQLite and checks the replies.
The probe records the input and output of each native migration and
inverse, identifying the program by its executable bytes. It also reads
both sessions' states at each step and every committed event in database
order after the resumed request.

The kernel checks all ten events against the schedule in `Trace`, including
the sessions, versions and fork target. Exactly one application on the
old version falls between the fork and activation. It checks all four
calls and ten state values against the same operations as the general
proof. In particular, the busy inverse receives `[102]` and returns `102`.

On 1 January 2027 the 0.4.2 kit on macOS 27.3 accepted the general proof
and the recorded run without axioms. Keeping the same proof, the kernel
refused each of three changes with `TypeMismatch`.

* Insert a second completion of the held request into the event list.
* Give the inverse the stale array `[2]` and record its result `2`.
* Leave the calls intact but restore the busy score to `2`.

The proof assumes the projection of the output expressions and the
recording harness are correct. It covers the admitted decoded states.
It does not verify the programs' parsers, generated machine code, SQLite,
host scheduling or deduplication after a lost reply.
