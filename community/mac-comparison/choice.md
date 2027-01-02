# Which kit did you use for the next build?

To time a build, skip to the [hardware check](#separate-checks-for-a-mac-or-an-outside-project)
or [try a source change with 0.4.3](#try-a-change-from-another-mac).
Neither needs MPE or counts as a kit choice.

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

Use Apple Silicon with macOS 26 or newer, Homebrew and the Xcode Command
Line Tools. Download the [timing scripts and example](https://parasxos.github.io/rattle-arm64/mac-check.zip)
([SHA256](https://parasxos.github.io/rattle-arm64/mac-check.zip.sha256)).
Run one command in the extracted folder or at the root of a full checkout.

**Already have Homebrew Rattle ARM64?** Keep it in place.

```sh
python3 -IB macos/package/dev/first_result.py --scenarios
```

**No Rattle yet?** If you want to install it, start here before running
`brew install`. This times the download and installation and leaves Rattle installed.

```sh
python3 -IB macos/package/dev/first_result.py --install --scenarios
```

The [timer](../../macos/package/dev/INSTALL-TEST.md#compare-the-same-work-across-macs)
prints local JSON and uploads nothing. On a base M1 or M2, look for
`"base_model": true`. `first_result_seconds` times the checked hello.
`install_to_result_seconds` includes the download and is null on an existing kit.
The library check and counter click come afterwards. Look for
`"library": "multiply checked"` and `"live_state": 10`.

To observe [memory pressure](pressure.md) on an installed kit, use that
sampling command instead. Leave your usual apps running.
The [full rebuild comparison](../mac-reproduction/README.md#compare-a-second-mac-with-the-m2-max)
requires the same tool versions as the reference Mac.

The rebuild, project and source exchange checks need a full checkout.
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
