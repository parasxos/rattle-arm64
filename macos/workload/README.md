# Use files, threads and memory in one Mac program

One compiled process writes files with Unicode names, a file of 3 MB, eight
files from eight threads, a map of 100,000 strings and 400 MiB of memory. It
is a finite test. **No proof covers these executables.**

```sh
python3 -B macos/locking/build.py /path/to/rattle-host "$PWD/workloads" \
  --source macos/workload/guest.rs --target macos
python3 -B macos/workload/check.py workloads/macos/* --runs 5
```

`build.py` needs Apple Silicon, the Xcode command line tools and a trusted
hosted compiler, such as `rattle-host` from the
[developer package](../package/dev/README.md). It builds [guest.rs](guest.rs)
with each of the three code generators.

RESULTS

## What it checks

`check.py` works out every answer, name and byte by itself, and compares them
with what the program prints. After the program ends it opens each file again
and expects exactly the files named here.

| Part | What has to hold |
| --- | --- |
| Names | Eight files in three nested folders keep their names byte for byte, in the listing too. The names are Romanian, Greek, Korean, Hebrew, emoji, decomposed letters, `ß` and 255 bytes of Chinese. One is renamed to Russian. |
| File | 3,000,000 bytes are the same after the file is closed and opened by name. |
| Threads | Eight threads are alive at once, since each waits for the others. Each reads its eighth of the file, copies it to a file of its own, opens that again and returns its digest through `join`. Together they add to one number under a lock 160,000 times. |
| Map | The map has 100,000 entries, then 66,666 after every third is removed. Each key gives its value, and a digest of all entries is right. |
| Memory | A block of 200 MiB and 200 blocks of 1 MiB are in use at once. New memory is zero, and no byte changes by itself. The system has to report a peak of at least 400 MiB. |
| Time | The parts take no longer than the whole, and the whole no longer than `check.py` measures from outside. A sleep of 50 ms takes at least that long, which a clock in the wrong unit would fail. |

## Sustained runs

```sh
python3 -B macos/workload/check.py workloads/macos/o3 --sustained 600
```

Eight threads repeat small rounds in one process until the time is up. Each
round writes a file of up to 200 kB, reads it again, renames, lists and removes
it, joins four more threads, fills and empties a map, and uses up to 7 MB of
memory. The number of bytes that each thread returns has to fit its number of rounds.
At the end no file may be left or open, and the memory in use must not grow
after the first quarter of the time.

SUSTAINED

## Test the check

```sh
python3 -B macos/workload/test_check.py -v
```

It builds `guest.rs` with rustc and expects the check to pass, and then to find
each of 20 planted faults, such as a composed name, a lost addition, a clock in
the wrong unit and memory that is never freed. It needs no Rattle compiler.
