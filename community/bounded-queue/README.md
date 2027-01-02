# From the first queue error to the proof goals

[Usman Ali’s bounded queue](https://github.com/usmanali-hub/rattlelab/tree/adede573f4a2744c0cda30827172ca1cb48a477d/projects/bounded-queue)
stores a fixed number of values in a ring. Can we check it on an M2 Max?

With Rattle ARM64 0.4.3 the first three errors concern `Vec::at_mut`
and `Vec::at`. Indexing gets past those. The [small patch](index-and-contracts.patch)
also brings the queue type and list operations into scope, uses the native
list constructor and binds the head and tail in the two contracts.

In the model, `get_or` supplies zero for an invalid index. The intended
invariant must establish that a real element is there. The runtime index
checks remain proof obligations. Review that assumption before using the model.

## Reproduce

Use the Mac kit and a clean, disposable checkout of
[rattlelab at adede57](https://github.com/usmanali-hub/rattlelab/tree/adede573f4a2744c0cda30827172ca1cb48a477d).
From its root, pass the absolute path to the downloaded patch.

```sh
git apply --check /path/to/index-and-contracts.patch &&
  git apply /path/to/index-and-contracts.patch
cd projects/bounded-queue
printf 'bounded_queue src/lib.rt std\n' > queue.crates
rattle-mac queue.crates --prove --library
```

The interface and contracts passed. The theorem step stopped with 11
diagnostics. Consider `size`. It promises that the count fits the buffer.
Its input facts only give ranges for the integers and the vector.

## Carry the bounds across calls

The [next patch](invariant.patch) adds a ghost field requiring the head
to be inside the buffer and the count to fit. This makes construction
and updates responsible for maintaining the bounds. It also supplies
the constructor's loop invariant and decreasing measure and uses the
generated names for the constructor and size proofs.

After applying the first patch, start again at the project repository root.

```sh
git apply --check /path/to/invariant.patch &&
  git apply /path/to/invariant.patch
cd projects/bounded-queue
rattle-mac queue.crates --prove --library
```

The checker no longer listed the size, constructor, indexing or overflow
goals. Four return goals remained out of 18, two in `push`, one in `pop`
and one in `peek`. It also reported three unresolved proof names and
a failed roundtrip tactic. The command exited 1. The queue is **unproved**.
One useful next lemma would show that `seq buf head n cap` has length
`n` by induction, allowing the head to vary at each step.

Both proposed patches carry the original project's [MIT licence](LICENSE).
