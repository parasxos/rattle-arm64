# Five compute kernels on Apple Silicon

On this M2 Max the spectral norm kernel went from 15.323 ms to 7.803 ms
in a paired O3 comparison. The faster of the two MPE paths on the revised
source took 9.567 ms. This meets the 5% target for the largest gap.
The change is in the kernel. Both compilers are unchanged.
Matrix multiplication still took 20.9% longer than the fastest MPE path.

## Where the gap was

Spectral norm took 17.445 ms with Rattle ARM64 O3 and 10.419 ms with
MPE native O3. It was our largest relative O3 slowdown, 67%. Even our
Quick build took 14.275 ms. Our O3 and Quick each lost by more than
5% in every one of nine rounds. Matrix multiplication also missed.

Medians in milliseconds on one busy M2 Max, 1 January 2027.
The two whole program columns use O3.

| Original | ARM64 baseline | ARM64 Quick | ARM64 O3 | ARM64 whole | MPE plain | MPE native O3 | MPE whole |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| Lookup | 344.931 | 48.762 | 39.253 | 39.381 | 323.371 | 45.734 | 46.559 |
| Sieve | 337.232 | 9.781 | 8.601 | 8.506 | 343.437 | 8.871 | 9.193 |
| Matrix | 472.542 | 29.939 | 5.819 | 5.742 | 495.891 | 4.762 | 4.972 |
| Spectral | 133.470 | 14.275 | 17.445 | 17.499 | 138.835 | 10.419 | 10.714 |
| N-body | 396.732 | 11.109 | 6.840 | 6.853 | 441.929 | 11.710 | 12.073 |

[Every original run](trial.json) includes its seed, result checksums,
nanoseconds and the starting one minute load average. We compare our
regular O3 median with the shortest peer median for each case. The test
is whether ours is at most 1.05 times that median. No rounding enters
the decision.

## Reusing denominators

The [direct version](direct.rs) calculates each denominator on every
matrix product. The [revised version](cached.rs) computes both tables
once in row order, including their construction in the timed work. The
two extra tables take 2.25 MiB at this size. They store denominators so
that each product uses the same divisions and summation order. Both
compilers get the same change.

[The second run](cached.json) interleaved the original binaries with
three new builds, rotating all six in each round. The original executable
hashes and the four sets of reference answers match the first run. The
Mac was quieter, so compare the paired columns below. The one minute load
average was 15.0 here and 57.7 to 75.3 during the first run.

| Milliseconds | ARM64 O3 before | After | MPE native before | After | MPE whole before | After |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| Lookup | 34.264 | 34.834 | 38.348 | 38.785 | 38.631 | 38.710 |
| Sieve | 7.485 | 7.369 | 7.671 | 7.649 | 7.680 | 7.722 |
| Matrix | 5.058 | 5.022 | 4.146 | 4.187 | 4.165 | 4.155 |
| Spectral | 15.323 | 7.803 | 9.126 | 9.567 | 9.133 | 9.621 |
| N-body | 6.044 | 5.982 | 10.244 | 10.277 | 10.302 | 10.311 |

Spectral norm took 7.513 to 7.825 ms with the revised ARM64 O3 build.
It finished ahead of both MPE builds in all nine rounds, even against
their original code. MPE itself ran faster with the original code. The
other four kernels are unchanged and show how much results can move
between builds. These timings describe one machine and these inputs.

## What ran

[The driver](run.py) assembles one Rust dialect source per version.
It takes seeded binary search and the prime sieve from
[work.rs](../../../macos/bench/workloads/work.rs), double precision matrix
multiplication and n-body simulation from [inputs.rs](../../../macos/bench/inputs/inputs.rs).
[The entry point](kernels.rs) takes the sizes and seed at runtime.
There are 400,000 lookups, a sieve to 3,000,000, a square product of
order 256, 40 matrix vector products of order 384 for spectral norm
and eight steps for 640 bodies. Timing with `Instant` includes input
generation and checksums, excluding process startup, printing and builds.

Round zero warms each binary with seed 7. Nine measured rounds cycle
through seeds 1, 2027 and 42, rotating which binary goes first.
Every run must exit zero with empty stderr and match rustc 1.100.1
with overflow checks on, including checksums over binary64 result bits.
This tests agreement on these inputs. No proof ran.

Use the [pinned Homebrew kits](../pins.json), with separate absolute paths
to the two launchers. From this directory run

```sh
python3 -B run.py --ours "$OUR" --mpe "$MPE" fresh-directory
python3 -B test_run.py
```

Rattle ARM64 0.4.2 uses `rattle-mac --unproved` with and without
`--quick`, and the kit's `rattle-host build --unproved -O3` through the
[existing benchmark helper](../../../macos/observe/hosted.py). Our whole
program and revised builds use two compiler threads. Each kernel runs
on one thread. MPE 2026.12.30 uses plain `rattle-mac` and `--native-o3`. Both O3 paths
also ran with `--whole-program`. MPE whole reported fallbacks in
library functions. In this staged Homebrew layout, MPE `--quick`
required a matching Quick compiler and BUILDINFO, and `--unproved-o3`
could not find `variant-b-llvm/build.sh`. Neither produced a program
to time. The records include those failures.
