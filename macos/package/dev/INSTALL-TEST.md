# Homebrew install and upgrade on Apple Silicon

The public formula targets macOS 26 and later. **0.4.0 was installed and
upgraded on macOS 26.7.3 and on 27.3**, [below](#checked-by-default-in-040).
The tests of 0.3.0 to 0.3.2 ran on macOS 27.3 only. A minimum version in a
Mach-O header does not show that a program ran on that version.

## Local setup

On December 27, 2026, the test used an Apple M2 Max with macOS 27.3
(26C62), the Apple command line tools and a private copy of
[Homebrew](https://github.com/Homebrew/brew/tree/6f60cd8822c523e746e8e21eb2dfb6f9e6df287c)
on a disposable APFS volume. The prefix started with an empty Cellar,
no taps and a separate home and cache. The test used the published tap
and Homebrew packages. The machine's normal Homebrew prefix was outside
the test PATH.

## Upgrade

The four [workflow steps](https://github.com/parasxos/rattle-arm64/blob/99a2f2c9a02abaae010c5a1ea82e9bf0c3568fb6/.github/workflows/mac-tap.yml) can be
replayed on a disposable Mac. Set the workflow environment variables and
point `RUNNER_TEMP` at an empty directory. Use a disposable tap because
the test switches between [0.1.1](https://github.com/parasxos/homebrew-tap/tree/9d021915c1ebfc92e3a370d91f1e727aa1a40873)
and [0.3.0](https://github.com/parasxos/homebrew-tap/tree/10ed8c1defd70b559f06392a8242af630c7caa22).

Homebrew installed 0.1.1 and upgraded it to 0.3.0 without a manual link.
The tap aliases `rattle` and `rattle-macos` resolved to the same prefix as
`rattle-arm64`. The shell found `rattle`, `rattle-mac`, `rattle-live` and
`rattle-trace`. The installed tools used Bash 5.3.20 and Python 3.13.18.
`xcrun vtool -show-build` reported `minos 26.0` for `rattle-host`,
`rattle-bootstrap` and `rattle-native`.

`brew test parasxos/tap/rattle-arm64` passed, including Quick and the single
file and project examples. With an empty PATH, the installed native linker
produced a program that passed strict signature verification and printed
`Hello from ARM64`. A counter edit changed the click result from 20 to 40.
Both clicks selected the expected action on line 30.

Uninstalling 0.3.0 removed all four commands from PATH. With automatic
install cleanup disabled for this test, Homebrew retained 0.1.1. The test
removed that older version and untapped the repository before testing the
fresh install.

An earlier interrupted upgrade left the package unlinked on retry. Only the
uninterrupted run above counts as a pass. While relocating dependencies to
the temporary prefix, Homebrew also logged signing errors for static libraries
from OpenSSL, gettext and ncurses and for ncurses terminal data. These files
are not Mach-O executables. The Rattle signature checks passed.

## Fresh install

With no Rattle installation or tap, the following commands installed
0.3.0 directly from tap commit `10ed8c1d` and printed `Hello from ARM64`.
The Homebrew download cache from the upgrade was available.

```sh
brew install parasxos/tap/rattle-arm64
rattle --help
rattle-mac "$(brew --prefix rattle-arm64)/libexec/examples/hello.rt" -o ./hello --unproved --run
brew uninstall parasxos/tap/rattle-arm64
```

All four commands resolved after installation. After uninstall, the same
Bash session still returned the cached path for `rattle`, failing the
initial removal check. A new shell with the same PATH found none of the
commands. The four links and the Rattle Cellar directory were absent.

## Proof driver upgrade to 0.3.1

On macOS 27.3 the isolated Homebrew prefix upgraded from 0.3.0 using
[the 0.3.1 formula](https://github.com/parasxos/homebrew-tap/blob/55a8a43c13f2adc52806f533122101fdf3fbd65a/Formula/rattle-arm64.rb).
The [driver archive](https://github.com/parasxos/rattle-arm64/tree/e9ae9efde6a5931ffd6ae56ec56da95292c933c9)
had SHA-256 `47bbfc0e0bac0e8b2644d4613240dc878f862361d7009b4ff4970543e280ae15`.
The installed emitter matched the local build and passed strict signature
verification. The [imported module test](host/README.md#imported-module-regression-on-apple-silicon)
ran with the installed Python and proof driver. The signed program returned
0 after the imported function changed to return 8. This test ran on 27.3 only.

## Project proof upgrade to 0.3.2

An isolated Homebrew prefix on Apple Silicon running macOS 27.3 upgraded
from 0.3.1 using [this formula](https://github.com/parasxos/homebrew-tap/blob/c15f8860fa5a0c0d3efc823d4cb10d2a957d8baa/Formula/rattle-arm64.rb).
Homebrew fetched the [driver archive](https://github.com/parasxos/rattle-arm64/tree/ac98ec749e32a595f522115b27f6163ac27e7e6f)
with SHA-256 `1a9073de68bdcde0284381249fd3bc441494ee7a354e00d2cf8ff46fcbb0eeb1`.
The installed driver files matched [the source](https://github.com/parasxos/rattle-arm64/tree/a25ec3c150e03e32bba6f7774ec5f1c1d94067da/macos/package/dev/host)
and the emitter passed strict signature verification.

The [project proof test](host/README.md#test-the-installed-project-proof-driver)
used the package's Python, compiler and driver with a minimal test prelude.
The program with the project specification and explicit `omega` proof passed
the MIR verdict. The signed executable exited 0. Changing the term to `8`
produced a diagnostic at `proofs/Lib.antt:5:32` and no executable.
This check did not rebuild the full standard library or run on macOS 26.

## Checked by default in 0.4.0

On December 30, 2026, the same Mac installed 0.4.0 into its normal Homebrew prefix from
[the public formula](https://github.com/parasxos/homebrew-tap/blob/cd779b700763caf315136c84436eb6e793a710da/Formula/rattle-arm64.rb).
No earlier version was installed. Homebrew fetched the package and the
[proof records](https://github.com/parasxos/rattle-arm64/releases/tag/v0.4.0) and finished in
3 minutes 49 seconds. The installed folder holds 8,245 files and 774.2 MB.

The [first command of the guide](README.md) took 41 seconds. It took all seven libraries from the
installed records, reported `Program MIR checked` and printed `Hello from ARM64`. The installed
driver also passed its [two controls](host/README.md): it refused a false postcondition and a
broken proof term, and it compiled what the verdict accepted after an imported file had changed.

The [workflow of 0.4.0](https://github.com/parasxos/rattle-arm64/blob/4a34c419e6a7777ff3200ce8d201b174b4e05c14/.github/workflows/mac-tap.yml) installs 0.3.2, upgrades it to 0.4.0 through
the tap and repeats these steps. It [passed on GitHub's runner](https://github.com/parasxos/rattle-arm64/actions/runs/52718498826)
with macOS 26.7.3 (25G342), with the live app and the removal of the package. The installed `rattle-mac` checks and
builds with an empty PATH too, since the formula gives it its own Python. The kit's own
`libexec/bin/rattle-mac` needs `--unproved` there.

## Upgrade to 0.4.1

The [workflow of 0.4.1](https://github.com/parasxos/rattle-arm64/blob/31e403e5be7f1a9bfc5718546f4c8c4d74a88e61/.github/workflows/mac-tap.yml) installs 0.4.0, upgrades it to 0.4.1 through
the tap and makes the same checks. It [passed on GitHub's runner](https://github.com/parasxos/rattle-arm64/actions/runs/52887238669)
with macOS 26.7.3.

On macOS 27.3, `brew upgrade parasxos/tap/rattle-arm64` put 0.4.1 in place of 0.4.0 from the public tap, in
47 seconds after the download: 8,245 files and 774.2 MB. The first checked build of hello took 29 seconds. It
took all seven libraries from the installed records, reported `Program MIR checked` and printed `Hello from ARM64`.

## Upgrade to 0.4.2

The [workflow of 0.4.2](https://github.com/parasxos/rattle-arm64/blob/8efc69943e3324989f5fd0cbd170b3ae0d0f599d/.github/workflows/mac-tap.yml) installs 0.4.1, upgrades it to 0.4.2 through
the tap and makes the same checks. It [passed on GitHub's runner](https://github.com/parasxos/rattle-arm64/actions/runs/53023321959).

On macOS 27.3, `brew upgrade parasxos/tap/rattle-arm64` put 0.4.2 in place of 0.4.1 from the public tap, on
31 December 2026. The checked `hello.rt` printed `Hello from ARM64`, and `rattle-mac test` ran a file with one test.

## Upgrade to 0.4.3

The [workflow of 0.4.3](https://github.com/parasxos/rattle-arm64/blob/bffd7a2feb6e8d66f23f84ddae25ff720a616368/.github/workflows/mac-tap.yml) installs 0.4.2, upgrades it to 0.4.3 through
the tap and makes the same checks. It [passed on GitHub's runner](https://github.com/parasxos/rattle-arm64/actions/runs/53254671509) with macOS 26.7.3.

On macOS 27.3, `brew upgrade parasxos/tap/rattle-arm64` put 0.4.3 in place of 0.4.2 from the public tap in 2 minutes
46 seconds, on 2 January 2027. The checked `hello.rt` printed `Hello from ARM64`, `brew test` passed, and the page of
`rattle-live new --web` kept its state in Safari through an edit, a reload and an undo.

## Time a first checked result

With an existing Homebrew installation of Rattle, run this from a checkout.

```sh
python3 -IB macos/package/dev/first_result.py
```

The [timer](first_result.py) runs the installed hello example with an empty
home directory. It keeps the packaged library records, drops personal Rattle
settings and requires the default MIR check, executable and exact output.
The build time starts at the installed command and stops after hello exits.
A build that skips the check gets no timing result.

On a separate Mac with Homebrew and developer tools already present, add
`--install` to fetch and install Rattle. This leaves it installed. The timer
refuses that option if Rattle is already present. The fetch uses a new
Homebrew download cache. Total time includes fetching, installation, locating
the kit and the first checked result. A fetch can include Homebrew work
and installation can still need the network. The cache byte count is the
size of regular files left in its downloads directory. The interface
counter includes all inbound traffic on the default interface, including
other applications. It stays empty if the interface changes, the counter
resets or the OS supplies no figure. Bytes attributable solely to the
download remain unknown. A build alone leaves transfer fields empty.

The goals on a base M series Mac are under 300 seconds overall and under
30 seconds for the checked command. The JSON includes the chip, macOS
version, load, installed version and source revision so a busy Max model
can be kept separate. Results stay on the Mac.

On 1 January 2027 the installed 0.4.2 example took 89.359 seconds on a
busy M2 Max with macOS 27.3. The starting one minute load average was
31.09. All seven library records were reused. The kit contained
774,628,677 bytes of regular files. This missed 30 seconds in that run.
Install time, network traffic and the base Mac result remain unmeasured.


### Compare the same work across Macs

For an installed kit, use a checkout containing the comparison fixtures.

```sh
python3 -IB macos/package/dev/first_result.py --scenarios > mac-result.json
```

Add `--install` for the first installation only. After timing the checked
program, this checks the [multiply library](../../../community/mac-comparison/fixtures/library.crates)
and asks the installed AppKit counter to process one click. The library
check emits no executable. A click must leave the counter at 10.
Neither is included in the hello time.

Keep base chips, Pro, Max and Ultra results separate. The timer reports
architecture, page and memory sizes, and the OS hypervisor flag combined
with the hardware model to classify a run as physical, virtual or unknown.
This is a local observation. Hosted jobs have a separate marker.
Neither a virtual guest nor a hosted job establishes a physical Mac trial.
The memory size reports installed capacity. It cannot establish a test
under memory pressure. The command uploads nothing.

On the [M2 Max run](first-m2-max-20270101.json) the library check passed
and the counter went to 10 on macOS 27.3. The first checked command took
175.63 seconds under a one minute load average of 252.58. That missed
the time goal. This was an existing kit with 16 KiB pages and 64 GiB of
physical memory. No base model or new installation was measured here.
