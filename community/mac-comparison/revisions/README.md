# What changed between Mac releases?

Keep dated copies of the observations in a private folder. The script reads
files, never invokes either compiler and never posts or edits a task.

For each release pair, copy [pins.json](../pins.json) and update the
observation date, host, SDK, versions, source revisions, formula URLs and
formula SHA256 digests. Verify those inputs independently. Use a fresh
directory for each port. Save successful help output under the command name,
for example `rattle-mac.txt` and `rattle-mac test.txt`. Use the same command
names across dates. Write just `[absent]` for a confirmed removal. A missing
observation of a previously measured command stops the comparison.

Optionally put a `features.json` in each folder with reviewed observations
from release notes or trials, for example
`{"project.default":"MIR checked"}`. Keep unchanged observations between
dates. Removing an entry means the capability was withdrawn. The tool
notices exact long options and lists such as `{build,test}`. Short flags,
subcommand prose and defaults require review. Changed help files are listed
even when only their wording changed. A missing help mention cannot establish
that an option fails. Keep the trial records with each snapshot.

From this directory, set `d` to a new observation folder with `ours` and
`mpe` subdirectories and `prior` to the earlier snapshot path.

```sh
python3 -B changes.py capture "$d/pins.json" "$d/ours" "$d/mpe" "$d/snapshot.json"
python3 -B changes.py diff "$prior" "$d/snapshot.json" "$d/links.json" \
    "$d/accepted.json" "$d/review.json"
python3 -B test_changes.py
```

A local `links.json` maps observations to relevant row IDs, for example
`{"rattle-mac --doctor":["setup"],"feature project.default":["build"]}`.
The accepted file is a JSON list of completed IDs, e.g. `["setup"]`.
The report separates affected completed IDs in `reopen` from work already
open. `add` contains proposed rows for newly differing, unmapped peer
observations. Verify those with a common input before changing a plan.
A different version number alone reopens nothing. All four input digests
are recorded in the report. Outputs cannot replace an existing file.

## A command that seemed to work on both versions

On 1 January 2027, both Mac releases returned zero for
`rattle-mac test --help`. The 0.4.1 driver had printed help for building a
file. Only 0.4.2 described a test command.

The input was the [first build](../first-build.md) after correcting the expectation
to 42. The first line of `main.rt` was the Apache 2.0 SPDX comment followed
by a blank line. From that project directory run

```sh
"$OLD/bin/rattle-mac" test app.crates --list
"$NEW/bin/rattle-mac" test app.crates --list
```

The [record](upgrade-20270101.json) includes the pins, inputs, help digests
and results. The older command came from the six package files
pinned by its formula. The newer one was the installed Homebrew kit.
Both used the same Python and Bash. The older parser refused the arguments
with status 2. The newer one listed `app::check_answer`. Listing a test
runs neither that test nor a proof.

The two measured MPE 2026.12.30 interfaces stayed fixed. All seven current
help texts matched the earlier capture. The change applied to starter and
project testing. The parent command's new reference to `test --help`
does not add a flag to the project builder. The reader now refuses the
generic help response in the test slot. Retain the original response with
the refusal record and use `[absent]` only after a behavior check.

## Live editing in 0.4.3

On 2 January 2027, the Homebrew kit on the same M2 Max gained a
browser starter. MPE already opened a local web app. Its formula and
the four measured help texts stayed unchanged. The earlier comparison
included only the compiler and driver help for MPE. We captured the
live and trace commands on both sides of this upgrade too.

The [release record](upgrade-20270102.json) lists the words that
appeared in help. For example, `--trace` appears in the trace help
because it describes how to start `rattle-live web`. The reference to
`project --help` also shows up in the parent command. Counting those
words would overstate what changed.

From the repository root with 0.4.3 installed, run each check separately
on a Mac desktop. Safari needs Remote Automation enabled. The canvas
check uses Chrome.

```sh
kit="$(brew --prefix rattle-arm64)/libexec"
python3 -IB macos/package/dev/live/web_smoke.py "$kit" --safari
python3 -IB macos/package/dev/live/web_smoke.py "$kit" --canvas
python3 -IB macos/package/dev/live/smoke.py "$kit"
```

In Safari the counter kept 10 through a saved edit and reload. A click
made 17. Undo restored the old increment and the next click made 27.
The canvas kept both views ticking through a rejected edit. The
AppKit counter also passed its click, migration and undo checks.

All five `--version --json` results identified the same compiler,
source revision and SDK. The starter listed the same test ID as 0.4.2.
The new test help offers `--workspace` for several crates or members.
These checks do not compare workspace coverage between ports.

The [first checked build](first-20270102.json) took 30.072 seconds.
It used the installed proof records and an empty user home. Run
`python3 -IB macos/package/dev/first_result.py --scenarios` to
repeat it. The library check and the click ran after timing. This
measurement excludes installation and uses a Max chip. It cannot
establish first use time on a base Mac.
