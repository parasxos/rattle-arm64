# Compare edit sessions with clean builds

[sessions.py](sessions.py) edits a small project while a compiler watches it. It
compares each build with a clean one, and checks that a failed build leaves the
app that runs alone and nothing that could pass for its own product. It runs on
Apple Silicon and on ARM64 Linux. All builds are **unproved**.

Run from the repository root with Python 3.11 or later, a trusted full `rattle`
for the machine, the matching library sources, and a new report. On a Mac it also
needs the Xcode command line tools and rustc.

```sh
python3 -B macos/hosted/test_sessions.py
python3 -B macos/hosted/sessions.py "$RATTLE" --library "$LIBRARY" -o report.json
```

`--prefix` gives `live.py` an installed kit. Without it, the check makes a
[bootstrap prefix](../bootstrap/README.md) with the given compiler.

## The edits

[Three crates](sessions-example/) build on each other. Every edit is in
[the lowest one](sessions-example/shapes.rs), so what changes above it does so
only because of its dependency. Each edit comes on top of the one before.

| State | Edit |
|---|---|
| `original` | none, the first build |
| `body` | the body of a private function |
| `generic` | the body of a generic function, which callers have copies of |
| `literal` | a constant that callers use |
| `text` | a string that gets longer |
| `layout` | the order of a struct's fields, and a wider one |
| `revert` | the original file again |
| `invalid` | a type error |
| `repair` | a third value for the constant |

## The sessions

* `rattle build --incremental` builds again when asked, and `--watch` by itself.
  Both patch their last program. Each is run with Quick and with `--baseline`.
* `live.py watch` keeps finished crates in a [cache](../bootstrap/README.md) and
  the last good program in its store. It uses the baseline generator.

## What each build has to do

A **successful build** has to be like a clean one, which a new process makes of
all ten crates into an empty folder.

* The compiler's own sessions have to give the same messages and a program with
  the same output for 15 inputs. Rustc's answers are in
  [expected.json](sessions-example/expected.json), and both have to equal them.
  The patched file has other bytes, which the
  [reference](../../rattle/docs/REFERENCE.md) allows. So the check also compares
  each function's instructions, with every address replaced by the function that
  it leads to or by a mark.
* The program that `live.py` activates has to have the clean build's bytes.

A **failed build** has to be told apart from the last app that runs.

* The session has to say `failed`, with a clean build's message, and leave no
  file at its output path. The clean build has to fail too and leave none.
* An app that was started from the last good build has to keep running and give
  that build's answers, during the failure and after the repair. On Linux it runs
  the very file that the session wrote, so its open file has to keep that build's
  digest as well.
* `live.py` has to report `rejected`, keep the version and answer the next action
  with the last good program.
* An incremental session that ends on a failed build has to exit with 1 and leave
  an empty folder.
