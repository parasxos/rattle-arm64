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

Press Control+C to stop the server. To try a checked build in the same shell, run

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
