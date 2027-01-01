# Inspect observed code

The native probe maps a recorded instruction to a C source line using Apple
debug information. For Rattle guest code, supply a function association and
two builds with matching machine bytes. These routes give different evidence.

## From a wrong value to a trial

Use an Apple Silicon Mac, the installed kit and this checkout. The command
starts a private [live page](../page) with a temporary copy of the counter.

```sh
export RATTLE_PREFIX=/opt/homebrew/opt/rattle-arm64/libexec
python3 -IB macos/trace/explain.py --native "$RATTLE_PREFIX" --demo --save trial.jsonl
```

Open the printed address. Keep it private. Click **Add 10** twice, then
click **count 14**. The first marked operation divided 10 by 2 in both
builds. The next one added 2 to 5 where the previous build multiplied
5 by 2. The page shows both sets of operands and the exact call in
`award.rt`. Choose `saturating_mul` and **Run trial**. Both builds
replay the last click from 7, so the trial should show 17. **Return to
live app** leaves the count at 14. Another click takes it to 21.

The trial builds one method edit in a fresh copy of the recorded source.
It checks all marked operations, the selected label and the whole output
state against the previous version. It never installs the trial or writes
back to the project. A concurrent change invalidates the selection. Stop
with Ctrl+C.

Omit `--save` to skip export. A new file receives one JSON line per
completed trial with version and journal numbers, operation number, line,
columns, operator names and match flag. Positions start at one and the
end column is exclusive. No input, operands, labels, output values, paths,
source text, tokens or action names go into that file. The temporary live
database does hold state and source in clear. Treat it as private.

For another trusted project, replace `--demo` with its manifest. This
starts a fresh live session. Build the reference first, then save an edit
and click an action. Follow [award.rt](award.rt) for the observation
format. Use one ordered sequence of public `u64` operations per action,
simple variable names or numbers and the single line macro spelling
shown there. Reserve stderr for those operations and the final count.
The last result must end the selected public text element as a decimal
word in the same position in both views. The owner sees marked operands
in the browser. Keep private data out of marks.

Only the four methods in [explain.py](explain.py) are supported. The
first observed difference may follow an unmarked cause. The preceding
build is a comparison supplied by the developer. Agreement on one input
does not establish correctness. The program runs under the Mac sandbox.
The compiler runs unconfined and builds without proof checking.

Run the counter check with headless Chrome from the checkout root.

```sh
RATTLE_PREFIX=/opt/homebrew/opt/rattle-arm64/libexec python3 -IB macos/trace/test_explain.py
```

## Send web clicks to an editor

Use the [local Mac preview](../package/dev/PREVIEW.md). The published 0.4.2
kit predates this feature. In a new directory, run

```sh
rattle-live new --web count-page
cd count-page
rattle-live web --trace --confine
```

Open the private address and click **Add 10**. In another terminal with
the same preview on PATH, change to `count-page` and run

```sh
rattle-trace events > clicks.jsonl
rattle-trace resolve clicks.jsonl --event 1
```

The first event points to `button!` in `widgets/lib.rt`, line 9, column 5,
in `stepper`. Keep the server running. In `main.rt`, change `STEP` to 7, save
and wait for **Add 7**. The identical resolve command must now fail with
`stale map`, even though the button's line stayed the same.

An editor can read a stream of JSON objects, one per line. Resume after
the last sequence it read. Click **Add 7** and watch for the new build.
Interrupt with Control+C when done.

```sh
rattle-trace events --after 1 --follow | tee next.jsonl
rattle-trace resolve next.jsonl
```

Each `rattle.click.v1` event names the absolute project entry point
(`project`), its live SQLite revision (`version`), executable SHA-256
(`build`), watched source fingerprint (`source`) and `sequence`.
A button action gives `event` `click`, its `kind` and `action`. Clicking
**source** or a drawing shape gives `event` `source` with a null action.
A mapped event has a relative `file`, one-based `line` and `column`, and
the enclosing top-level function name in `symbol`. These are macro marks
and a textual declaration lookup. An unsupported or unmarked location
has `unmapped` instead. The stream omits page text, application state
and access tokens. Keep the project paths and recorded actions private.

The stream includes history. Before opening a file, use `resolve` on
the saved event, optionally selecting a sequence with `--event` (default
last). It returns the checked event with an absolute `path`. It exits
nonzero without a location for unmarked, changed, expired or stale events.
This checks the original journal, active version, binary and project
files, including edits that have yet to build. Keep the original local
database even after stopping the server. It retains the latest 10,000
clicks recorded with `--trace`. Both commands take `--project` (default
`app.crates`) and `--db` (default `.rattle-live.sqlite` beside the entry
point). Only use trusted programs and local databases.

Run the installed example and its negative controls in headless Chrome
from the repository root with

```sh
RATTLE_PREFIX="$(rattle-live --prefix)" python3 -IB macos/trace/test_clicks.py
```

## Native probes on Apple Silicon

Use Python 3.9 or later and Xcode command line tools. Work in a new directory.
Starting from the checkout root, run these commands.

```sh
tool="$PWD/macos/trace/rat_trace.py"
sample="$PWD/macos/trace/score.c"
work=$(mktemp -d)
cd "$work"
python3 "$tool" build "$sample" first
python3 "$tool" record first first.json 7
python3 "$tool" element first first.json award
python3 "$tool" page first first.json browse.html
```

Open `browse.html` locally. Click **award** to reveal the observed source
line, context and build hash. These links come from `RAT_ELEMENT` markers
executed by the sample. The page has no script, server or browser extension.
It is a view of one recorded run. It cannot inspect an unrelated web page.
The HTML includes source text and traces contain the sampled integer values.
Keep them private.

The record command prints a runtime PC and a slide. Use those exact values.

```sh
python3 "$tool" pc first "$PC" --slide "$SLIDE"
```

The header records the address of the arm64 call instruction and the slide
of the main image. The lookup subtracts the slide, checks the function's
half-open address range, and matches its start and name against `nm`.
`dwarfdump` supplies the source location. The map binds the executable,
debug image and source by SHA-256, with a matching arm64 UUID. Keep the
original source at its recorded path. Use a single C translation unit and
thread. Marks must have unique element IDs. Standard error belongs to the
probe. The executable runs with your permissions. Use only trusted inputs.

## First observed difference

```sh
sed 's/3 \* level/4 * level/' "$sample" > other.c
python3 "$tool" build other.c second
python3 "$tool" record second second.json 7
python3 "$tool" diff first.json second.json
```

In this example, the third observation differs. The `bonus` function emits
21 in the first run and 28 in the second. The comparison checks the same
argument list, record order, mark kind, function, label and sampled value.
It ignores relocated addresses. A missing tail is reported at its first
missing event. Checksums and counts catch accidental truncation. The first
observed difference need not be the cause. Unmarked code, process environment
and external state are outside this comparison.

## Rattle guest functions

Use an unstripped Linux ARM64 PIE and the corresponding Mac executable.
The Linux link and Mac link must use the same object inputs and order.
List available symbols with `python3 macos/validate.py` as described by its
help. Supply the exact symbol spelling and an unambiguous source function.

```sh
python3 "$tool" bind "$SOURCE_RT" "$ELF" "$MACHO" guest \
  --symbol "$SYMBOL" --function "$FUNCTION"
python3 "$tool" pc guest "$PC" --slide "$SLIDE"
```

For this route, the tool uses the actual `__RRO` segment address from
[the Mach-O reader](../macho.py). It subtracts the runtime slide and that
anchor, then checks the Linux function's address and size. The
[byte checker](../validate.py) must accept the entire selected function,
so a rewritten system call, a duplicate, a missing name or a changed
instruction prevents the association. The stored map includes all three
file hashes.

The caller supplies the source association. The compiler's Mac assembly
has no statement-level debug mapping. Matching bytes confirm only the
selected function's machine code across the two images. The reported source
span is textual and cannot establish how that code was produced.

## Review two edits

```sh
python3 "$tool" edits original.rt left.rt right.rt
```

Supply three versions of one file in base, left, right order. Overlaps use
zero-based half-open line intervals in the base. An insertion has equal start
and end. Touching an insertion boundary counts as a possible conflict.
Identical edits are identified separately. Function spans use one-based
inclusive lines.

For named functions at the file root the checker compares the declaration,
outer attributes and contract clauses up to the body. Whitespace or comment
changes inside that text count too. Removed and added names are included.
The scanner skips nested items, methods, declarations without bodies and
contents of comments, strings and raw strings. It refuses duplicate root
functions. It does not expand macros, evaluate conditional compilation or
prove contract equivalence. For an AnTT file every textual edit is flagged
for review.

## Tests

Run `python3 -B macos/trace/test_trace.py -v`. The native tests compile and
run the C probe and check the offline page's links and locations. The guest
test uses the paired handwritten assembly fixture in
[test_validate.py](../test_validate.py) and needs LLVM LLD. It exercises
the machine-code mapping with an explicit illustrative source association.
It makes no claim that a Rattle compiler generated the fixture.
