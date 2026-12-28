# Fifteen workloads on a Mac

[work.rs](work.rs) is one Rust source with numeric loops, sorting, maps, lookup, parsing, hashing,
trees, a two-thread queue, files, a sieve, compression, decompression, atomics, a histogram and
floating point. rustc (`opt-level=3`, with and without overflow checks) and Rattle (baseline,
Quick, O3 and O3 over the whole program) compile it. [blood/work.blood](blood/work.blood) is the
same in Blood, function by function. [run.py](run.py) runs the programs in turn and fails unless
all of them print the same line for each workload.

```sh
python3 -B macos/bench/workloads/run.py compare --kit PREFIX --fetch-blood \
    --scale 4 --runs 11 --quiet 4 --report REPORT.txt --samples RUNS.json
python3 -B macos/bench/workloads/test_run.py    # which rounds count: needs no Mac
```

The kit needs `rattle-host`. `--fetch-blood` downloads the [pinned
archive](../README.md#run), and without it Blood is left out. In a round each build runs every
workload once, and ratios are taken within a round. `--quiet` is the most load over the last
minute that a round may start and end with. The runner waits for that and leaves out the others.
Time includes starting two processes, `/usr/bin/time` and the program, which the row `start` shows.
Instructions, cycles and memory are what `/usr/bin/time -l` counts.

## Results

[compare-m2.txt](compare-m2.txt), M2 Max, macOS 27.3, rustc 1.100.1, kit source fa65b7f528c9. The
machine ran other builds, with a load of about 100 to 150, so read instructions first and times
only as a rough guide.

| | O3 instructions over Rust's |
| --- | --- |
| Below Rust | maps 0.8, sieve 0.9 |
| Up to 1.3 | queue, files, sort, compress, decompress, hash, floats, tree, parse |
| Above | loops 1.4, lookup 1.4, histogram 1.6, atomics 2.8 |

The baseline generator retires about 10 to 53 times Rust's instructions.

This record is older than the Blood version and the build with overflow checks, so it has neither.

## Limits

One machine, three runs of each, under load.

- **Checks:** a `.rs` file is in Rattle's [Rust dialect](../../../rattle/tests/dialect/README.md),
  so an index out of range and an overflow stop these unproved Rattle builds. Blood checks both
  too. rustc at `opt-level=3` checks only the index, so the build with overflow checks is the like
  one. Each `compare` ends by giving both faults to every build.
- **Libraries:** the hash and tree maps, the channel, the allocator and number formatting are each
  language's own. The sort is written out in the source, so it compares compilers.
- **Blood:** it has no atomic maximum, so `atomics` uses a compare and exchange loop.
  `std.sys.Fs.write` syncs twice, which Rust's `fs::write` doesn't, so `files` opens, writes and
  closes instead. It is built with `--release --opt 3 --lto thin`.

## Fallbacks and code size

```sh
python3 -B macos/bench/workloads/run.py profile --kit PREFIX
```

It builds the same program and says which functions each generator left to the baseline, and why,
the size of the code, and time and instructions for compression, trees, numbers and atomics. In
[profile-m2.txt](profile-m2.txt):

| Build | Code bytes | Left to the baseline |
| --- | ---: | ---: |
| Rust | 281,704 | |
| Baseline | 747,816 | all |
| Quick | 261,464 | 13 |
| O3 | 272,648 | 0 |
| Whole program | 269,624 | 0 |

All 13 fallbacks are Quick's, for operations on vectors, most in the hash tables. `app::maps` is
one, and it costs: that workload takes Quick about six times O3's instructions. So O3's figures
involve no fallback, while Quick's maps measure mostly the baseline. The code sizes include the
linked standard library.

## Seeds and sizes

```sh
python3 -B macos/bench/workloads/run.py seeds --kit PREFIX --runs 5
```

Sorting, a histogram of skewed keys and an exact sum of floating point numbers, over three sizes
and three seeds, each given when the program runs. Each also runs with its input generation
alone, and the difference is the work. [seeds-m2.txt](seeds-m2.txt) gives CPU cycles with the
least and most of five runs. A row whose runs spread over more than a quarter of their median is
marked: 62 of 135 were, mostly the small sizes, under this load. Small differences between
builds, and any work figure near zero, say nothing. The largest sizes are the ones to read.
