# How long until the program prints 10?

On 1 January 2027 the two default builds printed the same answer.
MPE got there in 4.86 seconds. Rattle ARM64 took 53.68 seconds and
checked the program's contracts along the way.

To see the difference, try [this function](fixtures/wrong.rt). It
promises 42 and returns 43. Rattle ARM64 stopped at that exact goal
before writing a program. MPE's default built the program. We did
not run it. MPE also offers a proof mode. On this layout its proof
driver stopped looking for `wrong/src/lib.rt` before it could check
the contract. We have no verdict from that run.

## One project, two answers

We built [two crates](fixtures/app.crates), ran the result, changed the
argument from 5 to 6 and ran the new build. Every completed pair printed
`10` then `12` and exited zero. Numbers below include building and running
each program. Each cell represents one observation on a busy Mac.

| Proof setting | Kit | First result | After edit | Executable bytes |
| --- | --- | ---: | ---: | ---: |
| Default, program MIR checked | Rattle ARM64 0.4.2 | 53.68 s | 31.42 s | 421,020 |
| Default, plain | MPE 2026.12.30 | 4.86 s | 3.92 s | 504,040 |
| Off, `--unproved` | Rattle ARM64 | 3.50 s | 3.48 s | 421,020 |
| Off, plain | MPE | 3.01 s | 3.65 s | 504,040 |
| Explicit `--prove` | Rattle ARM64 | 48.82 s | 30.84 s | 421,020 |
| Explicit `--prove` | MPE | Missing staged source | Skipped | |

Only the two rows marked **Off** match on proof work. The MPE proof
driver expected `multiply/src/lib.rt` for the two-crate example.
We kept the flat fixture unchanged. The checked results cover Rattle's
intermediate representation (MIR). A Mac process theorem would have
to cover more, including the generated instructions and runtime.

## Twenty edits to a dependency

For the edit loop we picked the build, the slower of the two steps in
the first experiment. We changed the dependency this time and left the
caller alone. Both kits printed every expected result, from 15 to 110.

| Unchecked build and run | Rattle ARM64 0.4.2 | MPE 2026.12.30 |
| --- | ---: | ---: |
| Median | 3.901 s | 4.943 s |
| 95th percentile | 4.499 s | 5.702 s |
| Median build alone | 3.410 s | 4.574 s |
| Median run alone | 0.447 s | 0.372 s |

The target for this sample was a 20% lower median with no increase at
the 95th percentile. We measured a 21.1% lower median. MPE had a shorter
median for running the executable alone. The total is measured per edit.
Adding the two individual medians gives a different number.

To repeat, use the same paths as below and a fresh results directory.

```sh
python3 -B edits.py --ours "$OUR" --mpe "$MPE" edit-results
```

[All 20 pairs and the initial builds](edits-20270101.json) came from
the same Mac on 1 January. The initial one minute load average was 11.65.
Other jobs were active. The warmup compiled the original project and
printed 10. We excluded it, kept each kit's own cache, and changed only
the multiplier in `multiply.rt` from 2 through 22. We removed the prior
executable before each build and alternated which kit went first. We
required the exact output, empty stderr and exit zero. The 95th percentile
is the 19th of 20 sorted times. Neither compiler checked proofs in this
experiment. The default checked build and a checked dependency edit
remain separate questions.

## Other observations

| Frozen input | Rattle ARM64 | MPE |
| --- | --- | --- |
| [Single source](fixtures/hello.rt) | Printed `Hello from a Mac` in all three modes | Same output by default and with checks off. Explicit proof requires a manifest. |
| [False contract](fixtures/wrong.crates) | Both default and explicit proof rejected the 43 | Plain build succeeded. Explicit proof stopped before the goal. |
| [Library](fixtures/library.crates) | Checked the crate and its dependencies in 21.70 s. No executable requested. | The same flag expects a library directory. This invocation stopped during argument handling. |
| [Failing test](fixtures/fail.rt) | Discovered one test and reported the intended panic | The driver rejected the `test fail.rt` command before discovery. |
| [Live counter](fixtures/live.json) | 0, 10, 10, 17, 17, 27 | 0, 10, 10, 17, 17, 27 |

The last two command differences concern these launchers only. We did
not search for alternative ways to run each command in the source trees.

For the counter we used each kit's starter. Set the increment to 10, add,
save an increment of 7, add, restore the previous code, then add again.
Record the state after every step including the initial state.
With Rattle ARM64 we used `rattle-live new app`, then `build --installed main.rt`,
`send win`, `status --show-state` and `undo` under `rattle-live`. Rebuild
after changing `AWARD`. With MPE use `rattle-live new counter`, set `STEP`
to 10 in the starter, then run `rattle-live --json --folder ../live`.
Use the page's Add operation, save each source change, wait for the swap
and inspect with `rattle-trace --folder ../live look unit=first`. We
restored the earlier MPE source by saving it again. The two interaction
paths differ, so we compare states only.

## Repeat the command measurements

Use the [pinned formula resources and inputs](pins.json) and two separate
prefixes. We used the installed Homebrew 0.4.2 kit and unpacked the pinned
MPE resources under a temporary prefix. We substituted its paths in the
formula launchers. This kept the two commands with the same name separate.
The MPE compiler and our installed source and version are checked by the
runner. Check the two formulas separately.

```sh
python3 -B freeze.py --formulas "$OUR_FORMULA" "$MPE_FORMULA"
python3 -B measure.py --ours "$OUR" --mpe "$MPE" results
python3 -B test_measure.py
```

Set `OUR` and `MPE` to absolute paths to the respective `rattle-mac`
executables. Use a new results directory. Logs may contain local paths.
The live counter is a separate manual exercise.

The [machine record and 25 command results](measured-20270101.json)
include both source revisions, input hashes, arguments, build times,
run times, exit codes, stdout hashes, CPU and peak RSS. The host was an
M2 Max with 64 GiB, macOS 27.3 (26C62), Xcode 27.3 (27C47) and default SDK 27.3 (26C57).
This is the SDK reported by `xcrun`. A linker can select a
[different SDK](../mac-reproduction/README.md#compare-the-installed-files-to-the-release-staging-directory).
We did not capture the effective SDK of each command. The starting one minute load average was 45.95. No speed ranking
can be inferred from this sample.

Both kits used their baseline generators. The first kit alternated
between pairs. Each kit and mode got fresh source copies, HOME and
temporary storage. An edit reused its first build's directory. Bundled
proofs, libraries and system caches could still be reused. A failed
first build skipped its edit. Wall time uses a monotonic clock around
each command including the timing wrapper. CPU is user plus system time.
Peak RSS is the maximum reported by macOS `/usr/bin/time -lp` in bytes.
It does not sum simultaneous processes.

We corrected the library outcome and classified the launch and staging
errors from the original logs. The recorded times and statuses are unchanged.
