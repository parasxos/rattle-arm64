# The Darwin smoke probes of wcygan/rattle, compiled and run here

wcygan/rattle has a [smoke script](https://github.com/wcygan/rattle/blob/02ea19c125823f1d4cf46880b03e409fd852e521/rattle/scripts/arm64-selfhost-smoke.sh)
of 35 small sources for its self-hosted Mac compiler. It runs `check` on each,
31 to accept and 4 to refuse, and it checks the compiler's signature and looks
for X18 in the compiler. It compiles and runs none of the 35.

[smoke.py](smoke.py) gives the same 35 sources to our hosted compiler. It then
turns each into a native program that prints what the probe computes, and
compares it with rustc. All builds are **unproved**.

Run from the repository root on Apple Silicon with Python 3.11 or later, the
Xcode command line tools and rustc. Use a trusted native [hosted
compiler](../hosted/ARCHIVE.md) with the library sources from the same
installation, and a new output file. With the Homebrew package that is

```sh
kit="$(brew --prefix rattle-arm64)/libexec"
python3 -B macos/smoke/test_smoke.py
python3 -B macos/smoke/smoke.py "$kit/bin/rattle-host" \
  --library "$kit/share/rattle/library" -o "$PWD/smoke.json"
```

## What is checked

| Part | Requirement |
|---|---|
| Probe as the peer has it | The front end accepts it, or refuses it for the reason in [probes.py](probes.py), once alone and once on the way to code. A refusal leaves no output. |
| Probe with a `main` of its own | It also runs unchanged, exits with 0 and prints nothing. |
| Native program | The probe's own items and a `main` of ours, which calls them with a number from the command line. Its output has to be rustc's for 0, 1, 2, 7 and 1000. |
| Refused probe | The same, after the one edit that makes it valid. |
| Levels | Baseline, dev (the default) and O3, with the library at the same level |
| Signature | `codesign --verify --strict` accepts every program. |
| X18 | No instruction of the whole signed file names it: neither Rattle's functions nor the Mac runtime in C and assembly. |
| [darwin_kv](darwin_kv.rt) | The peer's demo of the standard library, byte for byte, prints the line in the peer's README. It writes and reads a file in `/tmp`. |

[map.tsv](map.tsv) names, for each probe, the closest of the 43 programs that
an earlier local check on this Mac had run, what that program lacked, and the
closest source in our test suites. 20 probes had no counterpart among the 43.
None of those was compared for more than its exit status, apart from two for
floats, and none was searched for X18.

## Controls

* In a copy of one program, the first instruction of `main` becomes
  `mov x18, x0`. The scan finds it, `codesign` refuses the file and macOS kills
  it at launch. Signed again, the file is valid, so only the scan can tell.
* A copy without a signature is refused and killed too.
* [x18.s](x18.s) names X18 in 12 instructions of different forms, and has near
  misses such as V18 and `#0x18`. The scan finds the 12.

@LOST@

## X18 in a Rattle program

Apple reserves X18, so a program may not count on it. Our Linux code generators
never use it, and the Mac programs have the same instructions. The scan reads
LLVM's disassembly of every section with code.

Between its functions a Rattle program has tables, whose words can look like
any instruction. The linker's list of functions tells them apart.
@TABLES@

[compiler.json](compiler.json) is the same search in the compiler itself, by
`python3 -B macos/smoke/registers.py "$kit/bin/rattle-host"`. The parts from
Rust and C never name X18. The compiler's own 13 million words come without a
list of functions, and 3,195 of them look like X18. For each, the search tries
every place where a function that gets to that word could start. For 3,189
there is none. The other six could only be functions of one instruction and a
trap, and stand among rows of table entries. As a control, the last word of
each of 1,009 real functions passes the same test.

This finds instructions. It is no proof that the compiler never writes X18. The
[theorems about X18](../../arm64-evidence/wc/README.md) are about other code.

## Recorded run

@RUN@

## Limits

* The probes are tiny and the inputs few. No theorem covers these programs.
* The probes come from the peer's script at one commit. We didn't run the peer's
  compiler, so this says nothing about its results.
* Without the compiler's symbols, the search in it assumes what holds for the
  programs here: a function starts at a multiple of 16 bytes and doesn't run
  into a word that isn't an instruction.
* A signature here is ad hoc. It shows that a file is unchanged since the
  linker wrote it, not who made it.
