# Redundant computation in Rattle

With two answers you can detect disagreement. With three answers you can
also select the value that occurred at least twice and report the position
and value of any outlier. The library compares exact `u64` values, including
zero and `u64::MAX`. It needs only `core`.

## Try the installed example

Development kits built from this checkout include the source crate and its
proofs. The published 0.4.2 kit predates this example. With a development kit
on your path, run these commands from a writable directory.

```sh
dir="$(rattle-live --prefix)/share/rattle/macos/redundant"
rattle-mac "$dir/lib.crates" --prove --library
rattle-mac "$dir/demo.crates" --prove -o ./demo
./demo
echo "$?"
```

Expect exit status 0 and no program output. The [example](example/main.rt)
doubles 21 by addition and multiplication. A third implementation deliberately
adds one. The pair reports `Disagree(42, 43)`. With the faulty run second,
the vote reports `Majority(42, Second, 43)`. The other checks exercise
agreement, both remaining outlier positions, three distinct answers and a
shared error. Each unexpected result has its own nonzero exit status.

## Use it in a project

Copy the library into a new subdirectory of the project. This keeps all
paths in the manifest relative to that project.

```sh
mkdir redundant
cp -R "$dir/src" "$dir/specs" "$dir/proofs" redundant/
```

For a program in `main.rt`, use these lines in `app.crates`. The library's
crate name must be `redundant`, as used in [its specification](specs/Lib.antt).

```text
redundant redundant/src/lib.rt
app main.rt redundant
```

If you already have the values, call `redundant::compare_two(a, b)` or
`redundant::compare_three(a, b, c)`. To run the computations, implement
`Run` for each one, holding its input in the value and specifying its answer
in the ghost member. Pass references to `run_two` or `run_three` as in the
example. The functions call each supplied computation in order. The
implementations can have different types. Repeating a reference uses the
same computation again.

| Inputs | Result |
| --- | --- |
| Two equal | `Pair::Agree(value)` |
| Two different | `Pair::Disagree(a, b)` |
| Three equal | `Vote::Unanimous(value)` |
| Exactly two equal | `Vote::Majority(value, position, other)` with `Outlier::First`, `Second` or `Third` |
| All different | `Vote::Split(a, b, c)` in input order, with no winner |

## What is checked

The [contracts](src/lib.rt) specify every result for any inputs. The
comparisons are total. The runners return the comparison of the answers
specified by their implementations. They are total when those calls are
total. They cannot recover from a panic or a computation that never returns.
The sample proves the expected exit status. The program verdict concerns
MIR in the ARM64 Linux model. It gives no guarantee about Mac execution.

An outlier is the run that disagrees. It could be the only correct one.
Two faulty runs returning the same value win the vote. The sample ends by
calling the faulty computation three times and accepting 43 unanimously.
A wrong input, a shared algorithm error, or a fault in the compiler,
hardware or voter can escape detection. The library makes no guarantee of
independent execution or fault isolation.

From a checkout, run `python3 -B macos/redundant/check.py "$(rattle-live --prefix)"`
to check and run the installed example, then change the first outlier to
the second in a temporary copy. The test requires the proof checker to
reject the changed return value.
