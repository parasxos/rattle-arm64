# Upstream's program tests on a Mac, in three modes

[suite.py](suite.py) builds the programs of upstream's own test suite as signed
Mac programs with one pinned compiler, and runs upstream's own check of each:
the exit status and every byte of stdout. It does so with the baseline
generator, with Quick and with O3. All builds are **unproved**.

| | baseline | Quick | O3 |
|---|---:|---:|---:|
| Pass | 872 | 871 | 872 |
| Fail | 14 | 15 | 15 |
| Left out | 91 | 91 | 91 |
| Tests | 977 | 977 | 978 |

This is one run on an Apple M2 Max with macOS 27.3. A test passes if all three
runs of its program do. Every program that was tried could be built, and none
ran out of time. The modes agree in all tests but one, `config:deeper_overflows`.

`results/MODE.tsv` has a line for each test: its status, the size and digest of
its output, what it wrote to stderr, the digest of the program, and for a test
that was left out the reason.

## What fails

[reasons.tsv](reasons.tsv) gives the cause of each failure. Nine tests show
**gaps of our Mac runtime**:

| Test | What the runtime does |
|---|---|
| `config:in_main_overflows`, `in_thread_overflows`, and `deeper_overflows` with Quick and O3 | It always reports a stack limit of 64 MiB, whatever `ulimit -s` says, so a recursion that should overflow finishes |
| `buffer_lists/offsets` | It refuses the flags of `pwritev2` |
| `buffer_lists/messages` | It passes on macOS's `EMSGSIZE` for a receive without a buffer, where Linux says `EAGAIN` |
| `library/net:empty` | It lets a receive into an empty buffer return before a datagram has arrived, so the result depends on timing. [Pull request 44](https://github.com/parasxos/rattle-arm64/pull/44) changes that, and isn't in this record |
| `library/paths:attributes` | It doesn't answer `fchownat` |
| `programs/linux/unclaimed` | It doesn't answer `clock_nanosleep` |

`deeper_overflows` passes at baseline, but not because the limit works there:
SEE

The other six ask for something that macOS does differently:
`library/io:extensions`, `library/net:options`, `library/paths:tree`,
`library/pointers/heap:rebuild`, and `programs/linux/options`, `others` and
`tcp`.

## What is left out

| Tests | Why |
|---:|---|
| 52 | **Programs that libc starts, most of them to call C or Rust.** This port has no tool that joins an arbitrary program to a Mach-O image. The compiler refuses to link one without: "the program calls foreign code through `call_each`, so it needs an `--image`" |
| 14 | macOS refuses the `ulimit` that the test sets first, such as `-s unlimited` or any `-v` |
| 10 | A crate's `#[test]` functions, which upstream runs with a shell script and a second harness for proved tests |
| 7 | Rattle libraries joined to an image with a foreign `main`, for which there is no tool here either |
| 4 | Assembly for x86-64 processors with AVX-512 |
| 4 | `config:large_code` and `large_data`, with and without O3: over 2 GiB of code or constants |

The first and the fourth are gaps of this port and not of macOS.

**Don't build `large_data` on a Mac by hand.** The Mac writer turns each byte
of an image into text, zeros too. Its 4.4 GB became 10.45 GB for each mode, and
filled most of a disk. `suite.py` therefore refuses images over 256 MiB, and
stops if less than 25 GB are free.

Upstream's suite has more kinds of tests, which build no program of their own
for a Mac and aren't counted here: 737 for the interpreter, 374 for compile
errors ([checked elsewhere](../../arm64-evidence/errors)), 66 of the logic, 12
of realigned ELF files and 23 others.

## Compiler fallbacks

| | baseline | Quick | O3 |
|---|---:|---:|---:|
| Functions in the programs | FUNCTIONS |
| Written by the baseline generator | all | LEFTQ | LEFTO |
| of those, in the tests' own crates | all | OWNQ | OWNO |
| Programs with such a function of their own | all | PQ | PO |
| Crates that needed a second try with fewer optimizations | | | 0 |

A function that is in two programs counts twice. [levels.py](../levels/levels.py)
finds these functions in the linked program by how their machine code starts,
and `results/fallbacks.json` names each. Thunks, where a call through a pointer
enters, aren't counted, since only the baseline generator writes them.

With O3 the compiler notes each function that it leaves, and gives one reason:
"shared code doesn't cover this use of a generic type or of a witness". With
Quick most have no note. Quick makes no copy of a generic function for callers
that share one, and leaves it to the baseline generator without saying so.
Two thirds of the functions that it does note use vector operations that it has
no code for.

## Next to another port

[punnerud/rattle-mpe](https://github.com/punnerud/rattle-mpe/blob/34685c235cdf5c1be1d395e260a3e2988b57c8e2/rattle/tools/arm64-port/upstream-tests/COUNTS.md)
publishes a verdict for each of 953 programs of the same suite, 902 of them
passes with its baseline compiler. 952 of those are among the 977 here:

PEER

So its higher total comes from the programs that call foreign code, and from
the gaps above. The verdicts are its own, and weren't repeated here. Its O3 run
has 900 passes of 921, for which it publishes no list of tests.

* `arrays/large` passes here. It has 2 GiB of zeros that aren't in the file.
* `library/process:variables` passes here for a poor reason: it wants `x86_64`
  and `.so`, and our `std::env::consts` says so on a Mac too.

## Run it

On Apple Silicon with macOS 26 or newer, Python 3.11 or later, rustc and the
Xcode command line tools, with a trusted native [hosted
compiler](../hosted/ARCHIVE.md) that matches the sources of the checkout:

```sh
python3 -B macos/suite/test_suite.py
python3 -B macos/suite/suite.py run COMPILER OUT --jobs 3
python3 -B macos/suite/suite.py collect OUT
python3 -B macos/suite/suite.py check
```

On a busy Mac `run` took about an hour and wrote some 100 MB. It goes on where
it stopped. `--only` takes some of the tests and `--modes` some of the modes.
`check` compares the results with the BUILD files, and complains about a missing
test, a pass that doesn't fit its declaration, a failure without a reason and a
reason without a failure. It runs on Linux too.

The script of each test is the one that upstream's rule writes, and only the
program's stderr is kept apart. The tests run one at a time.

## Limits

* One Mac, one version of macOS, and a finite set of programs. No theorem covers
  a Mac program here.
* The compiler is the one of [the comparison of two levels](../levels/README.md),
  built from the `rattle/` tree 77c423930871. The library, the tests, the Mac
  writer and the runtime are those of the tree 7ae0392ad679. The code generators
  differ between the two only in contracts and in one function that was split.
* Upstream declares an O3 test for 81 of these programs. For the others O3 is
  this script's own addition. The library is built in the same mode as the
  program, where upstream always takes it at O3.
* Upstream's declared status and output are for x86-64 Linux, and it declares
  nothing about stderr.
* 8 of the tests exist only in this repository: the five in `claims`,
  `arrays/far`, `library/edges` and `library/floats:spilled`.
