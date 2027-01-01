# Try the live Mac app with Homebrew 0.4.2

In a fresh terminal on Apple Silicon with macOS 26 or newer, start from a
trusted checkout of this repository. You need the [Homebrew installation](README.md)
of Rattle 0.4.2 and about 800 MB of free space. The preview copies your
installed compiler, then adds the tools in the checkout to a new directory.

```sh
work=$(mktemp -d)
python3 -IB macos/package/dev/preview.py "$work/kit" &&
  export PATH="$work/kit/bin:$work/kit/tools:$PATH"
rattle-mac --version
```

Look for `preview+0.4.2` and the path to your temporary compiler. If you see
another installation, stop and check the printed instructions.

```sh
cd "$work"
rattle-live new --web count-page
cd count-page
rattle-live web --confine
```

Open the private address in Safari. Press **Add 10**. In `main.rt`, change
`STEP` from 10 to 7, save and wait for **Add 7**. The count stays at 10.
Press **Add 7**, **Undo swap**, then **Add 10**. You should have 27.
The [live guide](live/README.md) explains what undo keeps. Only run
trusted programs. Saving can run code without a proof check.

Press Control+C to stop the server. Try the [counter that gets the wrong answer](live/README.md#see-why-the-counter-gives-14-instead-of-20)
or [exchange a proposed edit](live/README.md#move-a-proposed-edit-between-macs).
These commands use the preview in this shell. The 0.4.2 Homebrew commands
stay as they were.

To try a checked build in the same shell, run

```sh
rattle-mac "$work/kit/examples/hello.rt" -o "$work/hello" --run
```

Look for `Program MIR checked` and `Hello from ARM64`. The check applies
to the program's intermediate representation. The executable and Mac
runtime remain outside that guarantee.

Closing the terminal restores your usual commands. Keep any edits you
want before deleting the temporary folder. The preview depends on
Homebrew's Bash and Python. It is for local use only. Its version names
the source of the compiler. The tools come from the checkout you ran
[preview.py](preview.py) in. The helper checks the release inventories
and copies the installed proof cache when present. A build still checks
whether each record applies.

## Read the Mac call reference offline

With the preview selected, read the [Apple Silicon observations](../../darwin-clocks/REFERENCE.md)
on process launch, waiting, signal masks, interrupted sleeps and entropy.

```sh
cat "$(rattle-live --prefix)/share/rattle/macos/darwin-clocks/REFERENCE.md"
```

## Replay a checked build

From the checkout root in the preview shell, with the 0.4.2 library proof
records installed, build the [app returning 42](../../proofs/constant/main.rt).
The default build checks the application and reuses the core library record.
Use a new folder for the files.

```sh
out=$(mktemp -d)
rattle-mac macos/proofs/constant/app.crates -o "$out/app" \
  --record "$out/build.json" --keep-image "$out/image.elf" --keep-mir "$out/app.mir"
rattle-mac replay "$out/build.json" "$out/app" \
  --image "$out/image.elf" --mir "$out/app.mir" -o "$out/receipt.json"
rattle-mac replay "$out/receipt.json" "$out/app" \
  --image "$out/image.elf" --mir "$out/app.mir"
```

[Replay](../../native/replay.py) extends the original JSON under `replay`.
It accepts either record and recomputes all the replay fields. Start from
a trusted record or give `--expect SHA256` with its independently obtained
digest. The records are unsigned. The application never runs during replay.

* The command pins the [0.4.2 delivery manifest](../../../community/mac-reproduction/0.4.2-delivery.json)
  from the trusted checkout. It checks the source revision, compiler,
  native linker and file reader against the manifest and the record.
  It hashes the MIR, image and executable, then links the image again
  with `--checked`. The reader must accept the new file and its SHA256
  must match the recorded executable.
* The [image comparison](../../../arm64-evidence/wc/relax/holds.py)
  checks the mapped guest data, launcher target, text and stub patterns.
  Replay compares each stub's key load and final branch against the
  symbols from Apple's `nm`. For this app the check covered 9,628 guest
  words and 22 static system call sites. Only calls inside the image's
  function symbols count. The record lists unslid site and stub addresses.
* The MIR verdict belongs to the build. Replay does not check the
  application proof again, reproduce the compiler or establish its
  provenance. No proof connects this baseline MIR to the image. Actual
  startup, gate behavior, return and macOS execution remain open. See
  the [separate kernel check of one path](../../proofs/README.md#a-checked-baseline-program-returning-42).

The preview keeps 0.4.2's hosted driver because its digest is part of
the library proof cache key. Baseline and O3 use that driver directly.
The [Quick wrapper](preview_quick.py) uses the same driver with a
conservative message and record on every attempt. The release driver
could otherwise retain a Quick claim after retrying at baseline.
The checkout supplies the launcher and replay command. Homebrew 0.4.2
alone does not include replay.

For a release built with [bundle.py](bundle.py), use the kit that created
the record. The packer embeds the SHA256 of its own `BUILDINFO.json` in
the staged replay command. Replay compares the compiler revision and the
three tool digests with that inventory and the record. Trust starts with
the installed kit itself. The receipt gives the origin in
`replay.release.pins_from`. Replacing the whole kit, including its replay
command, lies outside this check. The [three mode examples](../../native/comparison/README.md)
stay at 0.4.2 even in a later kit.

To test refusals in a separate disposable preview, run this from the
checkout root. It tests a changed file, a matching change to the record,
a changed stub address in the receipt and a substituted file reader with
matching changes to the record and manifest.

```sh
python3 -IB macos/native/check_replay.py --kit "$(brew --prefix rattle-arm64)/libexec"
```

Add `--other-source` to exercise the release inventory in a disposable
copy with a synthetic revision. This still uses the 0.4.2 binaries.

### Compare baseline, Quick and O3

The [three examples](../../native/comparison/README.md) compare a checked
exit request, two kinds of fallback and a foreign call refused before
code generation. The first command reads the packaged receipts. The
second repeats all three constant builds and checks the signed files.
Omit `--case constant` to repeat every example. Neither command runs
an application or repeats the archived kernel proofs.

```sh
rattle-mac replay --modes
rattle-mac replay --modes --fresh --case constant
```

### Keep the UDP relay and its receipt together

The [relay](../../observe/service/README.md) forwards datagrams to stdout.
From a full trusted checkout with the preview selected, build it with the
packed library proofs. Keep its executable, image, MIR and receipt together.
Both expected hashes below come from the checkout, independently of the
files in `out`.

```sh
project=macos/observe/service
out=$(mktemp -d)
rattle-mac "$project/app.crates" -o "$out/relay" --record "$out/build.json" \
  --keep-image "$out/image.elf" --keep-mir "$out/relay.mir" &&
codesign --verify --strict "$out/relay" &&
rattle-mac replay "$out/build.json" "$out/relay" \
  --expect "$(shasum -a 256 "$project/record.json" | cut -d' ' -f1)" \
  --image "$out/image.elf" --mir "$out/relay.mir" -o "$out/receipt.json" &&
rattle-mac replay "$out/receipt.json" "$out/relay" \
  --expect "$(shasum -a 256 "$project/receipt.json" | cut -d' ' -f1)" \
  --image "$out/image.elf" --mir "$out/relay.mir"
```

The [receipt](../../observe/service/receipt.json) matched a fresh local
preview on macOS 27.3. The build reused all seven packed library proofs
and matched the [original record](../../observe/service/record.json).
Replay checked 13,412 guest words and 24 static call sites. It leaves the
link from the accepted MIR to the baseline image unproved. Gate execution
and the relay's protocol model are separate from these file checks.

To run the same five refusal checks on the relay in a disposable preview,
add `--relay` to the `check_replay.py` command above.

## Take the preview to a second Mac

If both Macs have the Homebrew 0.4.2 compiler, only one needs a full
checkout. On that Mac, run this from the repository root.

```sh
python3 -IB macos/package/dev/live/source_archive.py "$HOME/Downloads/rattle-live-source.tar.gz"
```

The [packer](live/source_archive.py) prints the commit and SHA256. It
archives the launchers, live tools, templates and their sources from
that commit. It leaves out the installed compiler, local databases and
work in progress. A change to a required input stops the command.

Copy the archive to Downloads on the second Mac. Check the SHA256
against the first Mac before unpacking trusted sources.

```sh
shasum -a 256 "$HOME/Downloads/rattle-live-source.tar.gz"
```

```sh
work=$(mktemp -d)
tar -xzf "$HOME/Downloads/rattle-live-source.tar.gz" -C "$work" &&
  python3 -IB "$work/rattle/macos/package/dev/preview.py" "$work/kit" &&
  export PATH="$work/kit/bin:$work/kit/tools:$PATH" &&
  rattle-trace explain --demo
```

Open the private address and press **Add 10** twice. Select **count 14**
to see where the extra six points went.
