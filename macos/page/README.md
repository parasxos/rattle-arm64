# A live page for a running program

`serve.py` runs a Rattle program behind a page on 127.0.0.1. A click runs one
action in a fresh process, as [macos/live.py](../live.py) does. Saving the
source builds it, migrates the state and swaps it in. The page follows.

```sh
export RATTLE_PREFIX=/path/to/rattle   # an installation or bootstrap prefix
cp macos/page/app/main.rt /some/new/directory/
python3 macos/page/serve.py --native "$RATTLE_PREFIX" /some/new/directory/main.rt
```

Open the printed URL. It carries the owner token of this run. Every request has
to name the exact Host, every POST the page's own Origin, and every API call
the token.

`python3 -B macos/page/test_page.py` (with `RATTLE_PREFIX` set) builds the
sample, clicks and reloads in headless Chrome with a fresh profile, edits the
source, and checks that another origin, host or token is refused.

## Where an element came from

[demo/](demo) is a program in three crates. `page` builds the elements, `widgets`
is a component library and `main.rt` uses both. `text!` and `button!` record
file, line and column, `within!` the chain of calls, and `unmarked` nothing,
which the page reports as such. The "source" button shows those lines from the
source that the running version was built from. `release.crates` takes
`page/release.rt` instead: the same program with no marks in its output or binary.

`python3 -B macos/page/test_marks.py` checks locations and chains of elements
from two crates, the release build, and the page.

Marks are made by these macros only. Code that builds elements another way has none.

## A timed drawing

`serve.py --tick 0.1 demo/scene.crates` also sends the action `tick` ten times a
second and draws the shapes that `circle!` and `rect!` make. A save swaps in
between two ticks and the state goes on. Every step is journaled with its state
before and after, and `App.replay` runs the journal again with the programs that
ran then. A click on a shape shows where it was drawn; Pause stops the timer.

`python3 -B macos/page/test_scene.py` edits the tick while it runs, checks the
count of ticks, replays, and selects the ball. Replaying old steps with the new
program has to fail.

Each tick is a process, so the rate is modest and not guaranteed. Replay is
exact only for a program that reads nothing but its input. The journal keeps
the last 10,000 steps, state included, unencrypted.

## Editors with their own copies

"Add editor" on the owner's page makes a copy of the source outside the project
(in `PROJECT.editors/NAME`) and shows a token for it. With that token a tool can
call two things: `POST /api/editor/build`, which builds the copy and stages it,
and `GET /api/editor/status`. Everything else is refused to it. On the page the
owner swaps a proposal in or rejects it, undoes a swap, and writes an editor's
changes back with "Keep in my files", a three-way merge against what the editor
was given that writes nothing if a save of the owner's overlaps. What it writes
is planned in the database first, so a server that dies there finishes at its
next start, and a save in the last moment is merged too (`test_keep.py`).

A restart keeps what the owner chose: the version that was swapped in or undone
to stays, and the sources are built again only if they or the compiler changed.
Tokens end with the server. Add an editor by its old name to give it a new one
for the copy that it has. [macos/recovery](../recovery) kills the server in all
of this.

An editor's status also lists notices: what another editor's last successful
build changed that the editor's own changed declarations use, as `body`,
`contract`, `signature` or `type`, with the new header for the last three. Text
that never built is not shown to anyone else. The reading is textual and covers
crate-root declarations only. `test_notices.py` checks a function and its caller.

`python3 -B macos/page/test_editors.py` drives the owner's page in Chrome and
the editor's calls, with a concurrent save.

Adding an editor confines the program from then on, since staging runs its
migration. This limits what the token can do, not what a process with access to
your files can: run an editor that can't read this database or your page. The
compiler runs unconfined on the editor's source, and `include_str!` there can
read any file you can.

## Preview and undo a project change

Use the ticket from the editor's build above. Stop the page and its watcher
before running these owner commands. Use the same compiler, project and
database as the page. Supply `--db FILE` if you chose a different database.

```sh
python3 -B macos/page/change.py --native "$RATTLE_PREFIX" app.crates preview "$ticket"
python3 -B macos/page/change.py --native "$RATTLE_PREFIX" app.crates apply "$ticket"
python3 -B macos/page/change.py --native "$RATTLE_PREFIX" app.crates status "$ticket"
python3 -B macos/page/change.py --native "$RATTLE_PREFIX" app.crates undo "$ticket"
```

Preview shows the source diff and whether the data and the result of `view`
change. Use `--action NAME` to compare another action or `--show-state` to
include the private data before and after migration. Both programs run
confined. The original program must recover the original data exactly.
Apply uses the staged executable and recorded sources even if the editor
has saved again. If the owner changed code or data, stage again.

Undo restores the previous executable and reverses the migration. Later
inputs survive only if migrating the result forward reproduces the complete
current data. A failed check, a newer activation or an overlapping save
stops undo. A separate save merges into the restored files and makes
`files_match` false until the watcher builds it.

The program, data and file plan commit together. Files are exchanged one at
a time. After an interruption, `status` or reopening the page finishes the
writes. Check `pending`, `files_match` and any `problem` for saves that raced
the exchange. Repeating the same command and ticket cannot switch twice.
The command handles edits to existing local Rattle source and manifest files
that the page recorded in full. Keep one owner and use a volume supporting
file exchange. The build remains unproved.

External effects stay committed. With `--effects FILE` the command reads
status counts from the project's separate [keyed store](../keyed/README.md).
It never dispatches, retracts or retries a receipt. The counts cover that
whole store, including effects unrelated to the change.

With `RATTLE_PREFIX` set, `python3 -B macos/page/test_change.py` builds two
versions of [the recovery project](../recovery/app), checks exact undo,
kills a worker after its first file exchange and resumes it. It also checks
later inputs, conflicting and independent saves, journal replay and a receipt
written to a local file.

## Take a reviewed change to another Mac

Stop both pages. On the first Mac export the ticket you previewed. Copy only
`change.json` to a Mac with the same project and its own page database.

```sh
python3 -B macos/page/exchange.py --native "$RATTLE_PREFIX" app.crates export change.json --ticket "$ticket"
```

Read the JSON before previewing. It holds the changed files in full, the two
source fingerprints and instructions to run the candidate's `migrate` on
apply and the base's `migrate` on undo. It contains no executable, ticket or
page data. Use trusted sources only. The compiler runs unconfined and the
fingerprints cannot identify who wrote the change.

```sh
python3 -B macos/page/exchange.py --native "$RATTLE_PREFIX" app.crates preview change.json
python3 -B macos/page/change.py --native "$RATTLE_PREFIX" app.crates apply "$local_ticket"
python3 -B macos/page/change.py --native "$RATTLE_PREFIX" app.crates undo "$local_ticket"
```

Preview checks the active build, local files and proposed sources before
compiling. It builds locally and checks both migrations on this Mac's data.
Use its returned `ticket` as `local_ticket` above. The same project limits
and `--db` option apply. Neither Mac needs a running server.

With `RATTLE_PREFIX` set, run `python3 -B macos/page/test_exchange.py --send change.json`
on one Mac and `python3 -B macos/page/test_exchange.py --receive change.json`
on the other. Compare the printed SHA256 values. Without arguments the test
uses two temporary projects on a single Mac.

## A trial of several editors, gated on a proof

A project with a `proof.crates` manifest gets a trial: each editor build is
merged with the others' onto the active version's source and the manifest is
checked with the [hosted proof driver](../package/dev/host/README.md). A newer
build cancels the running proof. An editor whose change does not merge or fails
the proof is left out. The owner activates exactly one proved revision; nothing
is activated while it is proving.

`python3 -B macos/page/test_compose.py` runs this on [proved/](proved), where
the rules carry contracts and one editor breaks one. It needs the hosted
compiler in `RATTLE_PREFIX` and Python 3.11.

What is proved is the crates that `proof.crates` names, not the page shell
around them. The verdict is on their MIR; the program that runs is built from
the same source by the ordinary unproved build.

## Private values

`Private` in [demo/page/lib.rt](demo/page/lib.rt) wraps text whose field no other
module can read: `map` and `join` give Private again, and `secret!` is the only
way onto the page. The server sends "[private]" instead, until that viewing
session asks with "Show". A session is one loaded document: a reload, closing
it, or 30 seconds of silence end it and its disclosures. The server no longer
sends the state to the page. See [demo/private.rt](demo/private.rt) and
`test_private.py`.

This keeps a program from showing such text by accident, not on purpose: the
function given to `map` sees it and could print it elsewhere. The program's
output, the database and the journal hold it in clear, and the source view shows
literals written in the source.

## From an address in a running program

`resolve.py record PREFIX PROJECT.crates RECORD` keeps the program it builds,
the ELF image of the same sources, their MIR and their text. `resolve.py attach
RECORD` starts that program in probe mode ([loaded/](loaded) shows how a program
offers it), takes its load address from `vmmap` and answers addresses: the
function, its MIR and its declaration, each line with where it came from. It
first compares the whole function in memory with the recorded bytes and refuses
other code. After an edit it shows the recorded revision and says so.

`python3 -B macos/page/test_resolve.py` (needs Node) runs this and the refusal
of another build of the same program.

The MIR and source are per function, not per instruction: the compiler writes no
line data, so the declaration is found by name, at the crate root only. Library
functions, and functions whose system calls the Mac linker rewrote, are not
resolved. The program reads its own memory for the check, so this trusts it.

Limits: one owner and trusted programs only. The token is in the URL, so anyone
who can read this user's screen or browser history during the run has it. Other
processes of the same user can read the database. The build is unproved.
