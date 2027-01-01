# Which kit did you use for the next build?

This [trial](cohort.md) is optional. Use one Apple Silicon Mac with macOS 26
or newer, the same SDK throughout and Python 3.11 or newer. Use
[ARM64 0.4.2 and MPE 2026.12.30](pins.json) for this comparison even if
Homebrew already offers a newer version.

## Get the two paths

Both commands have the same name. If you have both kits, set `OUR` and
`MPE` to their separate absolute paths ending in `bin/rattle-mac`.

If your current `rattle-mac` is MPE 2026.12.30, you can put our kit in a
temporary folder without changing your installation. Use a checkout of
this repository, Xcode Command Line Tools, Homebrew Bash, Python 3.13
and 2 GB of free space. Run these lines from the checkout root.

```sh
cd community/mac-comparison
MPE="$(command -v rattle-mac)"
trial="$(mktemp -d)"
python3 -IB try-kit.py "$trial/Rattle 0.4.2"
OUR="$trial/Rattle 0.4.2/bin/rattle-mac"
```

From `community/mac-comparison`, check the two compiler files before
trying either one. This reads the local files without running them.
It checks the ARM64 source revision and internal launcher too. It cannot
check the MPE libraries or what a custom wrapper invokes.

```sh
python3 -B choice.py --check --arm64 "$OUR" --mpe "$MPE"
```

## Try the same edit

From this directory, run the command once with your assigned first kit.
Use `--first arm64` instead if ARM64 goes first.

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
