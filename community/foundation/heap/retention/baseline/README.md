# How much RSS comes from earlier rounds?

Local measurement for [Foundation #1616](https://github.com/rattle-foundation/rattle/issues/1616), 2 January 2027.

The 1 MiB round began with 138.77 MiB resident after the smaller sizes. It ended with 154.84 MiB, an increase of 16.07 MiB. In its own process that same round ended with 16.40 MiB. The largest difference appeared one round earlier. The 4 KiB case left 8.77 MiB alone and 138.77 MiB after 64 B blocks. The difference of 130 MiB exceeds the 6.27 MiB left by the first round, consistent with the allocator changing how many empty segments it retains. This probe cannot identify individual retained mappings.

Medians of five runs per sequence. Each RSS reading is in MiB, each duration in milliseconds. “Release” follows an explicit call to std::alloc::release_kept() once at the end of the process's last round.

| Sequence | Block | Start | Held | Dropped | Release | Allocate and fill | Drop |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| Alone | 64 B | 0.34 | 354.77 | 6.27 | 4.27 | 45.75 | 18.76 |
| Alone | 4 KiB | 0.34 | 260.77 | 8.77 | 4.27 | 11.37 | 1.98 |
| Alone | 1 MiB | 0.33 | 257.34 | 16.40 | 0.34 | 288.61 | 15.67 |
| In order | 64 B | 0.34 | 354.77 | 6.27 | | 46.21 | 18.07 |
| In order | 4 KiB | 6.27 | 260.77 | 138.77 | | 10.12 | 1.48 |
| In order | 1 MiB | 138.77 | 394.77 | 154.84 | 4.27 | 165.33 | 15.29 |

## Method and scope

Each round holds 256 MiB of nonzero byte vectors inside a preallocated outer vector. RSS includes its metadata and the rest of the process. A separate Python process reads Rss from /proc/PID/smaps_rollup at synchronous pipe barriers. The child times allocation including initialization and the outer vector, then destruction separately. Timings exclude the sampling pauses and explicit release. The VM was shared and timings varied widely. See results.csv for all 30 rounds. Explicit release calls both heap::trim() and heap::release_kept(). No allocator modification, decay experiment, performance claim or proof verdict follows from this baseline.

Apple M2 Max, Docker Linux 7.0.14-linuxkit AArch64, 4096 byte pages, transparent huge pages set to always. This independent probe uses the Foundation heap from 31 December, predating the issue. The compiler and six supporting libraries are from the ARM64 port. The issue supplies no benchmark source or precise build revision, so differences from its measurements are expected.

* Foundation 3e22653e6810e6b75ae012f654f33dd083a10882, heap/src tree c7196975b374ba01053c36744ff6d7d5b652098f plus third_party/mimalloc tree 1adc4503b0843d9fe0269bc6565e7af53363003c for symlink targets.
* Port df8417eedc35ce2d97526083d147c26a0a85d595, core, os, access, global, alloc and std. Prebuilt ARM64 compiler SHA256 a583c9a83952427f8ee086b4e7b291c6214815023eba37cfc59ebe4c92a16e50. The build used -O3 --unproved. See build.txt for executable hashes.

## Repeat

To recompute the table from the recorded CSV, run `python3 -B summarize.py`. To repeat the measurement on ARM64 Linux, copy main.rt, measure.py, summarize.py, build.sh and reproduce.sh into a new directory. Export PORT and FOUNDATION pointing at local clones containing the pinned objects, and RATTLE pointing at the absolute compiler path. Run `bash reproduce.sh`. The recorded run used git archives streamed into Docker from the host, then build.sh and measure.py in the container. The wrapper combines these steps on one machine and was syntax checked only.
