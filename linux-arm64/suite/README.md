# Upstream's program tests on ARM64 Linux, in three modes

[run.py](run.py) runs the inventory of [the Mac suite](../../macos/suite) on ARM64 Linux: every program test that the
BUILD files below `rattle/tests` declare, with the baseline generator, Quick and O3. It uses upstream's own check of
each program, the exit status and every byte of stdout, and runs it three times. All builds are **unproved**.

| | baseline | Quick | O3 |
|---|---:|---:|---:|
| Pass | 890 | 889 | 892 |
| Expected crash: passed by ending in the declared trap or signal | 79 | 79 | 77 |
| Timeout | 0 | 0 | 2 |
| Unexplained failure | 0 | 0 | 0 |
| Architecture restriction (AVX-512) | 4 | 4 | 4 |
| Resource restriction, not run | 4 | 4 | 6 |
| Labels | 977 | 976 | 981 |
| On the Mac: pass / fail / left out | 872 / 14 / 91 | 871 / 15 / 91 | 872 / 15 / 91 |

This is one run with the sources of `3141a7c2d`, on kernel 7.0.14-linuxkit with 4,096-byte pages, gcc 13.3.0 and rustc
1.99.0-nightly, in a Docker container, which is a virtual machine on an Apple Silicon Mac, at 2 processors.
`results/MODE.tsv` has a line for every label, run or not.

The two timeouts are `ffi/reserve` and `ffi/chosen_reserve` at O3. Their recursion never ends, and at O3 it may spin
instead of overflowing, as the [reference](../../rattle/docs/REFERENCE.md) says. Upstream declares no O3 test of them.

## Next to the Mac

The 14 or 15 programs that fail on a Mac pass here. So do the programs that libc starts, which the Mac suite leaves out:
`run.py` links them with gcc and rustc as Bazel's rules do. It also builds the harnesses of the crates with `#[test]`
functions. Four tests are newer than the Mac's record: `language/float_equality`, `language/long_division` and the two
`library/integers:zero_bounds` tests. `check.py` prints the comparison label by label.

## Run it

On an ARM64 Linux machine with gcc, rustc, Python 3.12 or later, a git clone and a built Rattle compiler that matches
its sources:

```sh
python3 -B linux-arm64/suite/run.py --rattle PATH OUT
python3 -B linux-arm64/suite/check.py OUT/results
```

The first builds the library and about 2,900 programs in about half an hour at 2 processors, and needs 1 GB of disk. It
goes on where it stopped. The second checks a record against the BUILD files, and then changes it in five ways, each of
which it has to refuse. Without an argument it checks the record here, in seconds and on any system.

## Limits

* No proof is checked, and no theorem covers these executables. This is testing.
* One machine, one kernel and one page size.
* Not run: `config:large_code`, `large_data` and their O3 forms (over 2 GiB), `ffi/large` (over 5 GB) and
  `ffi/large_values` (about 22 GB of memory). `--large` runs them.
* The other kinds of upstream's tests, such as the interpreter's and those of compile errors, aren't program tests.
* The programs are linked by this script, not by Bazel. The library is built in the program's own mode.

## Verdicts

The programs above are unproved. [verdict.py](verdict.py) asks for the verdict on the same tests, so that the checker
accepts each program and what it accepts is what runs. It then runs the accepted executable with upstream's own check,
three times.

| | Quick | baseline | O3 |
|---|---:|---:|---:|
| Success: accepted, and ran as upstream expects | 727 | 727 | 727 |
| Success with assumptions | 5 | 5 | 6 |
| Unsupported goal | 0 | 0 | 0 |
| Runtime failure | 0 | 0 | 0 |
| Excluded: upstream declares it unproved | 221 | 221 | 222 |
| Excluded: a harness of `#[test]` functions, whose verdict is its own test | 10 | 10 | 10 |
| Excluded: code joined to a foreign image, which no verdict covers | 5 | 6 | 6 |
| Excluded: over 2 GiB of code or constants | 2 | 2 | 4 |
| Excluded: needs an x86-64 processor (AVX-512) | 4 | 4 | 4 |
| Excluded: takes over 5 GB of disk, or about 22 GB of memory | 2 | 2 | 2 |
| Labels | 976 | 977 | 981 |

The assumptions are foreign contracts, for the programs that libc starts, and axioms, for
`prover/axioms/classical`: its verdict names `Postulates.digit`, `Prim.Axiom.ac` and `Prim.Axiom.lem`, and upstream's
own test of it checks only the exit status. Neither is proved.

Four programs need `library/bump` or `library/arena`, and two need the antt libraries of their own logic. They ran
after the others, with the same sources and compiler, once Bazel had built those.

Two programs have to be refused, and are: [an overflow that nothing rules out](controls/overflow.rt) and
[a false `ensures`](controls/false_ensures.rt). A run asks for both before anything else.

[results/verdicts.tsv](results/verdicts.tsv) has a line for every label and level: the outcome, the assumptions and the
seconds of the compiler's steps. [results/verdicts-about.json](results/verdicts-about.json) names the sources, the
compiler and the library's theorems.

### Run it

On an ARM64 Linux machine where Bazel has built, in `rattle/`, the theorems of the libraries, the checked Linux logic
and the checked logic of the tests that declare one:

```sh
python3 -B linux-arm64/suite/verdict.py rattle OUT --revision "$(git rev-parse HEAD)" --jobs 2
```

It refuses a library that another compiler wrote, does Quick, then baseline, then O3, and goes on where it stopped. A
program takes about 8 seconds of the compiler's steps and 1 GB of memory, and the whole run took under 3 hours at 2
processors. With `--plan` it only lists what it would ask and what is left, on any system.
