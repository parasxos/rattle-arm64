# How long until the first checked result?

On an Apple Silicon Mac with macOS 26 or newer, use Homebrew, the Xcode
Command Line Tools and Python 3. Open Terminal in the folder containing
this file. Review the scripts before running them. Pick one command.

**Already installed Rattle ARM64 0.4.3 through Homebrew?** Time a checked
hello in a temporary home. The kit keeps its packaged proofs.

```sh
python3 -IB macos/package/dev/first_result.py --scenarios
```

**Installing for the first time?** This also fetches and installs
`parasxos/tap/rattle-arm64` and leaves it installed. Skip this if another
port already supplies your `rattle-mac` command.

```sh
python3 -IB macos/package/dev/first_result.py --install --scenarios
```

**Curious about memory pressure?** With the kit already installed, you
can use this instead. Keep your usual apps open. It observes system
pressure during the run and stops if the initial reading is unavailable.

```sh
python3 -IB community/mac-comparison/pressure.py --scenarios "$(brew --prefix rattle-arm64)"
```

## Read your result

`first_result_seconds` measures the checked hello. Only a fresh install
reports `install_to_result_seconds`. Download cache size measures files.
Interface traffic can include unrelated apps. The exact network cost
of the install is unknown.

After the timer stops, the library check prints `"library": "multiply checked"`
and a click on the native counter gives `"live_state": 10`. The hello
check covers program MIR. It makes no claim about the full running process.

The checks send no results. Keep your report local or review it before
sharing. Leave out paths, logs and personal information. The
[Mac trial](https://github.com/parasxos/rattle-arm64/issues/87) explains
how to contribute a result if you choose.
