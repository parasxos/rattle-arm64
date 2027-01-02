# Which kit did you use for the next build?

This [trial](cohort.md) is optional. Use one Apple Silicon Mac with macOS 26
or newer, the same SDK throughout and Python 3.11 or newer. Use
[ARM64 0.4.2 and MPE 2026.12.30](pins.json) for this comparison even if
Homebrew already offers a newer version.

## Get the two paths

Both commands have the same name. If you have both kits, set `OUR` and
`MPE` to their separate absolute paths ending in `bin/rattle-mac`.

If Homebrew has upgraded Rattle ARM64 to 0.4.3, leave it installed.
You can put 0.4.2 in a temporary folder. Use a checkout of
this repository, Xcode Command Line Tools, Homebrew Bash, Python 3.13
and 2 GB of free space. Run these lines from the checkout root.

```sh
cd community/mac-comparison
MPE="/absolute/path/to/MPE/bin/rattle-mac"
trial="$(mktemp -d)"
python3 -IB try-kit.py "$trial/Rattle 0.4.2"
OUR="$trial/Rattle 0.4.2/bin/rattle-mac"
```

Set `MPE` to the actual launcher for MPE 2026.12.30. If that is the kit
on your path, use `MPE="$(command -v rattle-mac)"`.
From `community/mac-comparison`, check the two compiler files before
trying either one. This reads the local files without running them.
It checks the ARM64 source revision and internal launcher too. It cannot
check the MPE libraries or what a custom wrapper invokes.

```sh
python3 -B choice.py --check --arm64 "$OUR" --mpe "$MPE"
```

## Try the same edit

From this directory, run the command once with your assigned first kit.
Use `--first arm64` instead if ARM64 goes first. This command repeats
the file check before building, even if you skipped `--check`.

```sh
python3 -B choice.py --first mpe --arm64 "$OUR" --mpe "$MPE"
```

Each kit builds the same two crates with its default options, first with
five and then with six. Expect 10 and 12, each with exit code zero.
The edit happens in a temporary copy. A failure stays in the summary.
Proof labels cover MIR only. The script sends nothing.

For your next real build use whichever kit you want, or neither. If you
want to share a result, copy only the four result lines and their kit
headings in order. Add the versions you used, any help for each kit, and
your actual next choice (`arm64`, `mpe`, `neither` or `tie`). If you have
not decided, leave it unanswered. Keep names, paths, logs and code private.

## Separate checks for a Mac or an outside project

For the hardware check alone, use the [installed Mac test](../../macos/package/dev/INSTALL-TEST.md#compare-the-same-work-across-macs).
It times a checked hello, checks a library and clicks a counter. It uses
the Homebrew installation. The temporary kit above stays separate.
The [full rebuild comparison](../mac-reproduction/README.md#compare-a-second-mac-with-the-m2-max)
requires the same tool versions as the reference Mac.
If you want to observe [memory pressure](pressure.md) during the hardware
check, use the sampling command there in place of the installed Mac test.
Leave your usual apps running. There is no need to force memory pressure.

For a project with its own tests, see the [Maraca example](../maraca/README.md).
Keep the project's revision and the kit version with the result. A project
build or a hardware measurement counts separately from a compiler choice.

## Try a change from another Mac

The [sample change](../../macos/page/exchange-example.json) edits two files
and migrates a counter. Review it first. To try it from the checkout root
with Homebrew 0.4.3, use the [installed receiver](../../macos/package/dev/live/README.md).
It works on a temporary project and needs no server.

```sh
export RATTLE_PREFIX="$(brew --prefix rattle-arm64)/libexec"
echo '089cb983957fd2ba9d1355fdd47d1499668985a87fd4d91d2b4361d5c456c88a  macos/page/exchange-example.json' | shasum -a 256 -c - &&
  "$RATTLE_PREFIX/tools/python3" -B macos/page/test_exchange.py --installed --receive macos/page/exchange-example.json
```

Look for a refused wrong base, an unchanged preview, a migration of local
data and then restoration of the files, program and data. With 0.4.2
omit `--installed` to use the [checkout receiver](../../macos/page/test_exchange.py).
Keep the kit version and command with your result. This separate check
does not change the pinned versions for the choice trial.
