# Why does the 4 KiB round leave 139 MiB resident?

Run the 4 KiB round in a fresh process and it leaves about 9 MiB. Run it
after a round of 64 byte allocations and it leaves about 139 MiB. Each
round allocates, fills and drops 256 MiB of vectors.

In the [baseline](baseline/), the final 1 MiB round of
[Foundation #1616](https://github.com/rattle-foundation/rattle/issues/1616)
started with 138.77 MiB resident. It ended with 154.84 MiB. The same
round alone ended with 16.40 MiB. So we measured the two earlier rounds
in isolation and looked at the allocator between them.

## The empty pool remembers the previous round

After the 64 byte round, the pool contained zero segments but its
[`given_up` counter](https://github.com/rattle-foundation/rattle/blob/df87be9e853fe0140a8286f93207a58004025fd7/rattle/library/heap/src/vacant.rt)
was 64. During the next allocation round its limit grew to 64.
After dropping all the 4 KiB blocks the pool held 64 empty segments of
2 MiB each. Calling `vacant::clear` between rounds reset the counter
and the pool stayed empty. The difference was **128 MiB** in all five
trials on each heap revision.

Resident memory after the 4 KiB drop, in KiB above each process's first
reading before allocating. Each cell had the same value in all five trials.

| Between rounds | [31 December](control/dec31/results.csv) | [0.1.0 heap](control/v0.1.0/results.csv) | Empty segments after drop |
| --- | ---: | ---: | ---: |
| Fresh process, no 64 byte round | 8,636 | 8,640 | 0 |
| No intervention | 141,760 | 141,764 | 64 |
| `vacant::clear` | 10,688 | 10,692 | 0 |
| `heap::release_kept` | 10,688 | 10,692 | 0 |
| `heap::trim` | 8,640 | 8,644 | 0 |
| `std::alloc::release_kept` | 8,640 | 8,644 | 0 |

The public wrapper calls trim and then release. Trim alone removed
another 2 MiB relative to clearing the pool. The separate spare was
present after every drop. The mapping behind those 2 MiB remains
unidentified. The trimmed sequence ended 4 KiB above the fresh case.

## Replay

From this directory, recompute both tables from the recorded data.

```sh
(cd baseline && python3 -B summarize.py)
(cd control/dec31 && python3 -B ../summarize.py)
(cd control/v0.1.0 && python3 -B ../summarize.py)
```

To collect new readings on ARM64 Linux, copy the files matching
`control/*.rt`, `control/*.sh` and `control/*.py` into an empty directory.
Export `PORT` and `FOUNDATION` pointing to local clones of this repository
and the Foundation repository. Set `RATTLE` to an absolute ARM64 Linux
compiler path. Run `bash reproduce.sh v0.1.0` there. Use a separate
directory for `bash reproduce.sh dec31`.

## Measurement boundaries

The [child](control/main.rt) pauses between phases while the
[parent](control/measure.py) reads RSS from `/proc/PID/smaps_rollup`.
A [test hook](control/hook.rt) in a private copy of the heap reads
allocator state at those pauses and exposes the clear operation. Use
it only with this single threaded child. Each case used a fresh process.
We rotated the order for five trials, with 30 processes per revision.

The [older heap](control/dec31/inputs.txt) and [0.1.0 heap](control/v0.1.0/inputs.txt)
were paired with the same ARM64 port libraries and compiler. Both builds
used `-O3 --unproved`. See the [December inputs and build](control/dec31/build.txt)
and [0.1.0 build](control/v0.1.0/build.txt). We staged sources in Docker,
checked tree IDs with the hook removed in memory, then ran the probe
on an M2 Max with 4 KiB Linux pages. The combined archive wrapper has
only been syntax checked. These measurements isolate retention in this
workload. They do not measure a decay policy, its cost or its proofs.
