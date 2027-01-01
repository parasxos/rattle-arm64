# Which application functions ran under O3?

All nine original runs gave the expected result on 1 January 2027. The three
compressors wrote the same stream. The three renderers produced the same
town. The mixed program printed the same integer, floating point and text
checksums. All 20 functions identified by sampling the optimized programs
used O3.

## One run per executable

Each cell gives **wall time in milliseconds** and **executable bytes**.
The timer covers starting the signed Mac program, doing the work and
collecting its output. Building, sampling and validating the answer are
separate. Other jobs were running on this M2 Max with macOS 27.3. The
initial one minute load average was 55.3. Use these as individual observations.
They cannot establish a typical speedup.

| Application | Rattle ARM64 0.4.2 strict O3 | Rattle ARM64 default generator | MPE 2026.12.30 default |
| --- | ---: | ---: | ---: |
| zlib level 6 | 34.94 ms / 421,020 | 5,204.92 ms / 883,356 | 2,848.42 ms / 1,167,968 |
| Ray tracer, town 64 × 36 | 182.02 ms / 1,015,452 | 5,997.77 ms / 1,824,540 | 6,428.70 ms / 2,554,880 |
| Mixed numbers and text | 210.95 ms / 354,972 | 530.17 ms / 619,164 | 540.49 ms / 906,864 |

[Raw measurements](results-20270101.json) include the source, compiler,
file and output hashes. These nine builds skipped proofs. We used the installed
ARM64 kit's compiler, library sources and native linker directly for both
`--baseline` and `-O3 --whole-program --no-fallback`. This measures our
default **generator**. The [follow-up](#both-installed-defaults) includes the
MIR check that the installed driver runs by default. MPE used its plain
`rattle-mac` route with its own library bundle. We did not compare the
fastest options available in both kits.

## Both installed defaults

On the same M2 Max, we also ran the plain Homebrew 0.4.2 command
`rattle-mac app.crates -o app`. Each executable passed signature verification.
Each run matched the arguments, input digest and decoded answer from all
three original runs for that application. The last column repeats the
original MPE observations. The timings are single samples taken at
different times under varying load.

| Application | Rattle checked build | Rattle default run / bytes | MPE default run / bytes |
| --- | ---: | ---: | ---: |
| zlib level 6 | 281.151 s | 2,299.07 ms / 883,356 | 2,848.42 ms / 1,167,968 |
| Ray tracer, town 64 × 36 | 284.013 s | 3,930.38 ms / 2,088,732 | 6,428.70 ms / 2,554,880 |
| Mixed numbers and text | 31.847 s | 546.11 ms / 685,212 | 540.49 ms / 906,864 |

The [checked records](checked-20270101.json) include the additional
proof inputs. The driver reused seven library records on each build.
It checked the program MIR. The proof stops before the Mac process.
The default generator used the portable bodies of six assembly functions
in zlib and one in the renderer. The O3 profile and its fallback check
below apply only to the strict O3 builds.

To repeat these three builds, put the 0.4.2 Homebrew driver on your
path. Run the following from this directory in a full checkout. Each
destination must be new.

```sh
for app in compress demo numbers
do
  python3 -B checked.py "$app" "checked-$app" || break
done
```

## What had to match

* [zlib](../../../macos/compression/build.py) compressed 2,054,160 bytes
  into 506,697. The input concatenates the compressor crates' `.rt` files
  in dependency order, sorted by path within each crate, eight times.
  Python zlib had to decode the complete stream to the original input,
  with no trailing bytes.
* The [ray tracer](../../../macos/raytracer/README.md) used the fast
  renderer. We checked the PPM header, size and digest against the
  [independent Rust image](../../../macos/raytracer/pictures.json).
  Our manifest reader inserts `core`. MPE initially reported a missing
  `core` in `lanes`. Its final manifest lists that dependency explicitly.
  The trial checks that the two manifests describe the same crates and
  dependencies. No application source changed.
* [Numbers](../../../macos/bench/fallback/programs/numbers.rs) ran 100,000
  iterations with seed 1. We checked all 63 output bytes against the
  [earlier multi-compiler run](../../../macos/bench/fallback/results/cycles.json)
  and independently reproduced the digest with Rust 1.100.1.

Each run had to exit zero and leave stderr empty.

## What the profiler saw

We sampled separate O3 runs for one second at 1 ms intervals, using a
longer input to keep the process alive. Each profile run had its own
output check. The table lists the leading functions by sampled hits.
The JSON lists every matched function, its code digest, the offset in
the Mac file and hits by instruction offset.

| Profile input | O3 functions sampled | Leading O3 functions and hits | Baseline fallbacks |
| --- | ---: | --- | ---: |
| zlib, 512 copies | 7 | `deflate::planned::plan_long` 362, `hurry` 41, `longest` 33 | 0 |
| Town, 480 × 270 | 12 | `fast::threads::impl-Job::band` 4,132, `fast::cast::impl-Walk::follow` 3,521, `enter` 3,214 | 0 |
| Numbers, 5,000,000 iterations | 1 | `numbers::main` 756 | 0 |

We use the collapsed top frames in the Mac `sample` report. It lists
instruction addresses seen at least five times. We map the addresses
inside the guest text back to the ELF symbols and
[compare every byte](../../../macos/validate.py) of the selected functions
with the signed Mac file. A missing or ambiguous hot symbol fails the
trial. Hits can come from many threads. The samples only cover part of
each longer run. In particular, the mixed program has one application
body after optimization. The profile cannot separate its inlined loops.

We also scan **all** named functions in each strict image using the
[generator entry patterns](../../../macos/modes/README.md). A baseline
fallback fails even without a compiler note. The three images contain
2, 32 and 4 baseline thunks respectively. These are entry points for
indirect calls. The scan counts them separately and rejects any that
appear among the hot functions. No Mac process theorem was checked.

## Repeat from this directory

Use Python 3.11 or newer, a full checkout, native Apple Silicon and the
[two pinned kits](../measured.md). Choose a fresh results directory.
Only run trusted compiler and application sources.

```sh
python3 -B test_trial.py
python3 -B trial.py --ours "$OUR" --mpe "$MPE" application-results
```

The test reads the archived results and checks the comparison rules
offline. The trial builds and runs the programs, keeps the logs and
profiles in the results directory and writes `results.json` only after
the checks pass. To reproduce the two mixed program references with
the same Rust compiler, run

```sh
rustc --edition=2024 -O -Coverflow-checks=on ../../../macos/bench/fallback/programs/numbers.rs -o application-results/reference
application-results/reference 100000 1 | shasum -a 256
application-results/reference 5000000 1 | shasum -a 256
```
