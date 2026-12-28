# Reusing the layouts of generic types

A compiler asks for the size of the same types over and over. This compares how
this compiler and [wcygan/rattle](https://github.com/wcygan/rattle) keep an
answer, and what each does when it has none. Both run on the same fixed lists of
types:

* **Ours** is the crate [`layout`](../../../rattle/compiler/backend/abi/layout),
  called as the code generators call it.
* **Theirs** is `arm64_baseline/src/layout.rt` before and after commit
  [`0db2e7ea0`](https://github.com/wcygan/rattle/commit/0db2e7ea01a1f36211b0c00c87d336a185fc0dac),
  which added its caches. Their
  [note on it](https://github.com/wcygan/rattle/blob/02ea19c125823f1d4cf46880b03e409fd852e521/docs/arm64-refinement.md#L77-L80)
  reports a 75-crate compile in 1.63 s that took 35.57 s before.

## Result

* **Both gain from reuse.** On the types of the standard library ours is 5.0
  times as fast as without reuse, and theirs 2.4 times as fast as before. On the
  made-up types the gains are 6 to 32 times for ours and 3 to 53 for theirs.
* **Theirs is faster on three of the four lists**: 1.7 times on the library, 1.3
  on closed types and 4.5 on unused parameters. Ours is 1.9 times as fast where
  the layout depends on the arguments. The two don't do the same work. Ours also
  finds the unused values that an `Option` can take, while theirs gives a plain
  enum 8 bytes for its tag.
* **Ours never guesses.** Of the 58,300 types that the library's functions name it
  leaves 6,667 to the running program, since they depend on a parameter. Theirs
  has no such answer and makes up a size, 8,619 times on the same types (39,815
  times before the change).
* **Ours uses about the same stack at any depth**, at most 7.2 KiB with `-O3` and
  25.9 KiB at baseline. Theirs uses as much on the library, but more with each
  level of nesting, up to 48 KiB and 257 KiB.
* **No edit left a stale layout** in either.

## What is measured

| Workload | Declarations | Functions that ask | What they name |
| --- | ---: | ---: | --- |
| closed | 73 | 2,000 | the same 64 structs without parameters, nested up to 3 deep |
| unused | 73 | 2,000 | `Vec`, `Box` and a map around an argument that few others have, and a tree of boxes |
| generic | 73 | 2,000 | `Option`, a pair and an enum that hold their argument by value |
| library | 10,243 | 18,366 | every term that may be a type in the MIR of `core`, `os`, `access`, `global`, `alloc`, `heap` and `std` |
| deep-N | N | 1 | a struct in a struct, N deep |
| nested-N | 1 | 1 | a generic struct as its own argument, N deep |

[`src/work.rt`](src/work.rt) makes them, with no seed and no clock. The
columns are ways to answer:

| Column | What it reuses |
| --- | --- |
| none | nothing from one function to the next |
| items | the layout that a type keeps when it is the same for all arguments, such as that of `Vec<T>` |
| table | what a thread has laid out for earlier functions |
| both | both, which is what this compiler does |
| before, after | wcygan's file before and after its change |

All programs are built without proofs by the `rattle-host` of the 0.3.0 kit, so
their code differs only in the source. One round declares all types and then
asks for all sizes.

### Time

Milliseconds for one round with `-O3`, the median of 7 runs on a quiet
Neoverse N2 (GitHub's `ubuntu-24.04-arm`). No median is over 2% above its least
run.

| Workload | none | items | table | both | before | after |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| closed | 14.80 | 1.41 | 0.39 | 0.47 | 10.70 | 0.37 |
| unused | 16.69 | 2.43 | 11.33 | 2.69 | 31.80 | 0.60 |
| generic | 6.13 | 4.06 | 0.73 | 0.76 | 4.28 | 1.47 |
| library | 27.12 | 11.59 | 4.72 | 5.44 | 7.76 | 3.28 |

Millions of instructions for the same on an Apple M2 Max with macOS 27.3. That
Mac was busy with other work (a load of about 300), so its times say little.
They are in `results.json` with the cycles.

| Workload | none | items | table | both | before | after |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| closed | 169.8 | 17.3 | 6.5 | 7.1 | 124.3 | 5.4 |
| unused | 181.4 | 28.6 | 108.1 | 25.5 | 402.0 | 8.3 |
| generic | 67.7 | 47.8 | 9.4 | 9.6 | 55.1 | 19.6 |
| library | 293.3 | 122.9 | 47.9 | 54.9 | 97.5 | 35.7 |

At baseline all are 50 to 105 times slower, in the same order but for `items` and
`both`, which swap places on `unused`.

### Reuse and fallbacks

How often each did what while the functions asked. `reused` is a type's own
kept layout, `shared` the thread's table, which counts all terms of a function,
and `worked` a layout made from the declaration. `stopped` is a type that was
left to the running program without looking at its fields again. `too deep` and
`guessed` are the places where theirs returns a fixed size, 8 or 16 bytes, at its
depth limit or for a term that it can't follow.

| Workload and engine | asked | reused | shared | worked | stopped | too deep | guessed | left unknown |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| closed none | 16000 | 0 | 0 | 40000 | 0 | 0 | 0 | 0 |
| closed both | 16000 | 64 | 15936 | 0 | 0 | 0 | 0 | 0 |
| closed before | 16000 | 0 | 0 | 232000 | 0 | 0 | 0 | 0 |
| closed after | 16000 | 16080 | 0 | 64 | 0 | 0 | 0 | 0 |
| unused none | 20000 | 0 | 0 | 52000 | 0 | 0 | 0 | 0 |
| unused both | 20000 | 10018 | 5982 | 2000 | 0 | 0 | 0 | 0 |
| unused before | 20000 | 0 | 0 | 670000 | 0 | 210000 | 2000 | 0 |
| unused after | 20000 | 18080 | 0 | 2072 | 0 | 0 | 0 | 0 |
| generic none | 16000 | 0 | 0 | 18000 | 0 | 0 | 0 | 4000 |
| generic both | 16000 | 16 | 15584 | 272 | 128 | 0 | 0 | 4000 |
| generic before | 16000 | 0 | 0 | 82000 | 0 | 0 | 4000 | 0 |
| generic after | 16000 | 14016 | 0 | 26032 | 0 | 0 | 4000 | 0 |
| library none | 58300 | 0 | 104 | 66850 | 0 | 0 | 0 | 6667 |
| library both | 58300 | 1222 | 61907 | 1477 | 591 | 0 | 0 | 6667 |
| library before | 58300 | 0 | 0 | 130530 | 0 | 6825 | 32990 | 0 |
| library after | 58300 | 34983 | 0 | 20285 | 0 | 0 | 8619 | 0 |

The guesses in `unused` changed no answer, since they were for arguments that
don't matter to the size. Those in `generic` are the two types of each function
that hold its own parameter. In the library, `before` and `after` give different sizes.

At its limit theirs goes on with a wrong size and doesn't say so. Structs that nest
deeper than 4 were wrong before the change, and deeper than 43 are now, though
the limit is called 128. For arguments it is over 8 (16 was the next depth
tried) and now 126. Ours is right to 128 and refuses 129.

### Peak stack

Bytes below the caller's stack pointer that asking wrote to, with `-O3`:

| Workload | none | items | table | both | before | after |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| closed | 4,768 | 3,128 | 4,768 | 3,312 | 1,632 | 2,544 |
| unused | 5,344 | 4,768 | 5,344 | 4,768 | 2,712 | 2,544 |
| generic | 5,344 | 5,344 | 5,344 | 5,344 | 1,728 | 2,168 |
| library | 5,344 | 5,344 | 5,344 | 5,344 | 2,712 | 4,616 |
| deep-8 | 4,768 | 3,128 | 4,768 | 3,128 | 2,120 | 4,912 |
| deep-43 | 4,768 | 3,128 | 4,768 | 3,128 | 2,120 | 25,496 |
| deep-128 | 4,768 | 3,128 | 4,768 | 3,128 | 2,120 | 25,496 |
| nested-8 | 4,768 | 4,768 | 4,768 | 4,768 | 2,120 | 3,568 |
| nested-126 | 4,768 | 4,768 | 4,768 | 4,768 | 3,576 | 48,880 |
| nested-128 | 4,768 | 4,768 | 4,768 | 4,768 | 3,576 | 49,128 |

At baseline, which is the closer case, since wcygan's own generator doesn't
optimize either:

| Workload | none | items | table | both | before | after |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| closed | 23,424 | 12,808 | 23,424 | 13,848 | 14,680 | 17,928 |
| unused | 23,424 | 21,272 | 23,424 | 21,272 | 31,928 | 17,928 |
| generic | 24,176 | 23,352 | 24,176 | 23,352 | 18,520 | 13,784 |
| library | 24,736 | 23,352 | 24,736 | 23,352 | 30,568 | 28,232 |
| deep-8 | 23,424 | 11,928 | 23,424 | 11,928 | 18,904 | 34,376 |
| deep-43 | 23,424 | 11,928 | 23,424 | 11,928 | 18,904 | 178,296 |
| deep-128 | 23,424 | 11,928 | 23,424 | 11,928 | 18,904 | 178,296 |
| nested-8 | 23,424 | 23,424 | 23,424 | 23,424 | 24,024 | 20,168 |
| nested-126 | 23,424 | 23,424 | 23,424 | 23,424 | 42,392 | 261,832 |
| nested-128 | 23,424 | 23,424 | 23,424 | 23,424 | 42,392 | 263,640 |

Each struct level costs theirs 592 bytes with `-O3` and 4,112 at baseline, in three
calls. That fits their 0.2 to 4.9 KiB for a frame. The frames of about 250 KiB that they
give for the code before don't show here: our baseline code for it needs 42 KiB
in all at its limit of 16. They would come from their own code generator, which this
doesn't run.

Declaring is in `results.json`. It takes ours at most 7,376 and 26,472 bytes, since
that is when it lays out the types that keep a layout, and theirs 1,552 and 9,168.

The programs run in an emulator that fills the stack before each phase and then
looks for the lowest byte that changed. A frame that is made but not written to
doesn't count. Compared with the least stack pointer in 51 of the runs, that
missed at most 250 bytes.

### Edits

Each edit adds a field to one type or takes it away again, and then all functions
ask again. A clean start has to give the same answers. `leaf` is a struct that
three others hold in turn, `top` one that no type holds, and `vec` is
`Vec<T>`. Microseconds on the Neoverse N2:

| Edit | both: laid out again | update | ask all | after: update | ask all |
| --- | ---: | ---: | ---: | ---: | ---: |
| closed, leaf | 4 | 7.8 | 423.9 | 0.6 | 358.5 |
| closed, top | 1 | 5.4 | 429.0 | 0.6 | 358.2 |
| closed, vec | 1 | 5.3 | 424.1 | 0.6 | 358.2 |
| unused, leaf | 4 | 14.3 | 2,660.1 | 0.8 | 587.7 |
| unused, top | 1 | 10.7 | 2,614.4 | 0.9 | 586.5 |
| unused, vec | 1 | 10.6 | 2,625.1 | 0.8 | 585.4 |
| generic, leaf | 4 | 8.6 | 717.8 | 0.7 | 1,457.4 |
| generic, top | 1 | 6.0 | 713.4 | 0.7 | 1,456.3 |
| generic, vec | 1 | 5.9 | 713.0 | 0.7 | 1,455.9 |

Ours uses the compiler's own `engine`, which lays out the edited type and those
whose parts have changed. Theirs forgets every kept layout.

## Run it

```sh
python3 -B macos/bench/layouts/reuse.py build KIT/bin/rattle-host WORK
python3 -B macos/bench/layouts/reuse.py check WORK -o check.json
python3 -B macos/bench/layouts/reuse.py time WORK -o times.json
python3 -B macos/bench/layouts/test_reuse.py
```

`build` needs a Mac and the network, for wcygan's two files, which are fetched at
their commits and checked by digest. For the stack, add `--target
aarch64-linux`, and then run `reuse.py stack` on any machine that has the Python
package `unicorn` 2.1.4. `reuse.py table` prints the tables above from
[`results.json`](results.json).

The counts come from a third program, for which `reuse.py` adds a call at each of
these places to copies of the sources. It gives the same answers as the timed
ones.

## What this doesn't show

* How long either compiler takes. Laying out types is one part of that, and
  their 21.8 times is for whole compiles with their own compiler.
* That the sizes are right, beyond `deep` and `nested`. The two follow different
  rules, so only answers of the same side are compared. The proofs of our crate
  are for x86-64.
* More than one thread. Each thread of this compiler has its own table.
* A real program's types. Only those of the library are real, and only their
  own functions ask.
