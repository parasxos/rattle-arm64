# Reordering on ARM64 hardware

An ARM64 processor may let other threads see the accesses of a thread in
another order than the program has them, unless the instructions forbid it.
Here two threads race on two words, millions of times, and the program counts
every outcome that no interleaving of the two explains. Such an outcome is
called a witness. Rattle's code for the ordered operations must never show
one. The same program with the order taken out of its instructions has to,
or else the test couldn't have noticed.

[arm64-evidence/atomics](../atomics/README.md) reads the order of the same
operations from the machine code.

## Results

@@RESULTS@@

## The tests

`x` and `y` start at 0 and lie on cache lines of their own.

| Shape | First thread | Second thread | Witness |
| --- | --- | --- | --- |
| `message` | `x = 1; y = 1` | reads `y`, then `x` | it sees the new `y` and the old `x` |
| `stores` | `x = 1; y = 2` | `y = 1; x = 2` | both words end as 1 |
| `observe` | `x = 2; y = 1` | reads `y`, then `x = 1` | it sees the new `y`, and `x` ends as 2 |
| `replace` | `x = 1; y = 1` | `y = 2`, then reads `x` | it sees the old `x`, and `y` ends as 2 |
| `buffer` | `x = 1`, then reads `y` | `y = 1`, then reads `x` | both see 0 |
| `loads` | reads `x`, then `y = 1` | reads `y`, then `x = 1` | both see 1 |
| `record` | writes eight plain words, then the flag `y` | reads the flag, then the words | it sees the flag and an old word |

They are also known as MP, 2+2W, S, R, SB and LB. Each comes in these forms:

| Form | Accesses | Instructions in Quick and O3 |
| --- | --- | --- |
| `ra` | `store(Release)`, `load(Acquire)` | `stlr`, `ldar` |
| `sc` | `store(SeqCst)`, `load(SeqCst)` | `swpal`, `ldar` |
| `rmw` | `swap(AcqRel)`, `fetch_add(0, AcqRel)` | `swpal`, `ldaddal` |
| `fence` | plain, with `fence(SeqCst)` between | a `swpal` on the own stack between them |
| `plain` | plain | O3: `str`, `ldr`. Quick: `stlr`, `ldar` |

`record` has only `ra`, `sc` and `plain`, for its flag. The plain accesses
race, which the language leaves undefined, so a witness in `plain` is no
fault of the compiler. They show what the processor does with instructions
that have no order.

With `ra`, the language allows the witnesses of `stores`, `replace` and
`buffer`. Arm forbids them for `stlr` and `ldar`, and that is what is checked.

## How it runs

- [litmus.py](litmus.py) writes the program and enumerates the interleavings
  of each test. A witness is any other outcome, also a value that nobody
  wrote.
- A round has 128 pairs of words. Which thread has which word in its cache
  changes from round to round. In half of the rounds the threads wait for each
  other before each pair, and in the others they run freely.
- [order.py](order.py) runs each function in the emulator of
  `arm64-evidence/atomics`, checks what it does on its own, and works out from
  Arm's rules whether its accesses stay in order. This tells which tests must
  have no witness.
- It also makes the weakened programs. It takes the acquire and the release
  from every ordered access of one function, or of both (`ldar` becomes `ldr`,
  `swpal` becomes `swp`), and puts a `nop` in place of a fence. It then checks
  that the function still does the same on its own and is no longer in order.
- [run.py](run.py) races all of them in turn. The weakened programs are in a
  temporary folder, run a quarter of the rounds, and are deleted.

## Run it

On an Apple Silicon Mac, with a `rattle-host`:

```sh
python3 -B arm64-evidence/reordering/run.py OUT --host PREFIX/bin/rattle-host
```

On ARM64 Linux, with the programs that the Mac built, which are in `linux`:

```sh
python3 -B arm64-evidence/reordering/run.py OUT --programs arm64-evidence/reordering/linux
```

Both write `OUT/results.json`. The
[workflow](../../.github/workflows/reordering.yml) does the second on a hosted
machine. Two cores have to be free most of the time, or few of the races are
close.

## What it does not show

- Millions of races without a witness are no proof. They would have shown the
  mistakes that the weakened programs stand for, where those have witnesses on
  the same processor. Where they have none, the 0 says nothing.
- No processor here showed `loads` without order, though Arm allows it.
- Two threads and two words only. Nothing here tests whether two readers can
  disagree about the order of two writers.
- All words are `u32`. The atomics folder covers the other types.
- The baseline generator isn't covered. Its order comes from library functions
  that the test program shares, so they can't be weakened for one test alone.
