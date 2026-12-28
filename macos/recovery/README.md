# Killing the live hosts

The [page server](../page/README.md) and the [keyed store](../keyed/README.md)
answer an input, a save, a build, a swap or a payment when it is done. check.py
kills them with SIGKILL, starts them again and compares what they hold with what
they had answered: every acknowledged one is there once, an unanswered one at
most once, and a refused one not at all.

```sh
export RATTLE_PREFIX=/path/to/rattle   # an installation or bootstrap prefix
python3 -B macos/recovery/check.py sweep
python3 -B macos/recovery/check.py storm --kills 40 --slow 50000
python3 -B macos/recovery/check.py storm --kills 40 --slow 1000 --stalled 1500000 --every 40
```

* `sweep` takes 14 phases one by one. A library inserted into the host
  ([storage.c](storage.c)) counts its calls that change a file, and each run dies
  before another one of them. Between two such calls a kill leaves the same files,
  so this covers every place in a phase (of a row of writes to one file only the
  first, middle and last). In phases that read sources, the host is also stopped
  at each call while the owner and an editor save.
* `storm` lets eleven clients work at once (inputs, payments, the owner's saves,
  swaps, undos and keeps, two editors, a dispatcher, version switches) and kills
  the host at random moments, sometimes again while it starts. With `--slow` each
  sync takes up to that many microseconds and another call a tenth. With
  `--stalled` one sync in `--every` takes longer than the hosts wait for a lock,
  which is cut from 30 seconds to one for this.

After each start the check reads the log of inputs that the program itself keeps,
the versions and their sources, the history, the journal (which has to replay),
the owner's and the editors' files, the effects and the receipts. It repeats only
what is missing, decides effects in review by looking at the receipts, and at the
end expects one receipt for each payment. `--macos DIR` tests another checkout.

RESULTS

## What it does not show

* A kill leaves what the system has already taken. A power cut or a crash of
  macOS can lose more, and nothing here tests that.
* Random kills cover some orders of concurrent work, not all. Only the owner's
  and an editor's saves are tried at every call.
* The program, app/, is a real Rattle program and every action runs it confined.
  Its builds are copies of eight programs compiled before, so no kill hits a
  running compiler.
* An owner's editor that saves an old buffer over a kept change removes it, as
  with any other tool that writes the file.
* After a restart an editor gets no notices about another's build from before.
