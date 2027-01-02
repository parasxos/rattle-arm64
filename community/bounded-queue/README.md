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
diagnostics. The queue is **unproved**. The first useful goal is
`size`. It promises that the count fits the buffer. Its input facts only
give ranges for the integers and the vector. The struct still needs to
carry the invariant that relates the count and the buffer across method calls.

The patch is a proposed change to the original project and carries its
[MIT licence](LICENSE). It does not modify the proof file.
