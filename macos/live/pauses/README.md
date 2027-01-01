# How long does a tap wait during a change?

The [counter](counter.rt) switches between a number and a one element
array. Each tap asks the local host to switch programs before adding one.
The page keeps polling while the button receives 24 taps at 150 ms
intervals. Each state includes a string that must survive every change.

On 1 January 2027 the 64 byte sample went from 213.8 to 42.0 ms at the
95th percentile. We used 100 ms as the target for this sample. All 72 taps
in each run reached the page, the counter never went backwards and each
payload came back intact.

| Payload | Before, median / p95 | After, median / p95 | After, swap median / p95 | Server peak MiB before / after |
| --- | ---: | ---: | ---: | ---: |
| 64 bytes | 191.3 / 213.8 ms | 33.3 / 42.0 ms | 8.62 / 9.73 ms | 46.70 / 42.89 |
| 4 KiB | 196.1 / 400.1 ms | 33.2 / 87.4 ms | 9.22 / 31.55 ms | 46.69 / 44.83 |
| 64 KiB | 200.85 / 212.2 ms | 39.75 / 47.3 ms | 9.93 / 12.68 ms | 49.38 / 44.86 |

The [before](before.json) and [after](after.json) samples used the same
two local executables built with the 0.4.2 kit on one busy M2 Max with
macOS 27.3. Each payload has a fresh server process. The memory column
uses that process's peak resident size. Chrome and compiler memory are
outside it. The page measures time from a scripted button click to the
first animation frame that sees the corresponding or a later count.
This includes the request, swap, action, view and reply. It excludes
compilation and physical display latency. The swap column times the
lock wait and migration alone. Each p95 uses the nearest rank.

## Repeat

Use an Apple Silicon Mac with macOS 26 or newer, Google Chrome and
`rattle-mac` on your path. From the repository root run

```sh
python3 -IB macos/live/pauses/measure.py
```

The two trusted counters build without proofs. The test uses a new
Chrome profile and a temporary database. To compare host revisions with
identical binaries, pass `--programs PLAIN WRAPPED`. Build PLAIN from
`counter.rt`. For WRAPPED set `WRAP` to true. Use the same measurement
script with the earlier host at `62c54be66`.

## What changed

An unconfined local page can keep up to four executables of at most
4 MiB each. Each launch checks that the file still matches the requested
bytes. A mismatch stops the action and drops the stored files. An active
request keeps its own file through eviction. Every transition still starts
a new process. Confined actions, larger files and standalone commands
continue to use a fresh temporary directory. The numbers here apply to the
unconfined development host only.
