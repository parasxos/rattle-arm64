# What a successful Quick build gives us

A request for Quick can end in a baseline build. The useful fact is which
attempt returned the bytes.

[The generator](../../../rattle/compiler/backend/build/src/quick.rt) has
two contracts for the same result. On success, `quick` supplies
`BuildsFast` for the bytes and `fresh` gives an empty retry list.
[`quick_of_success`](../../../rattle/compiler/backend/aarch64/proofs/refinement/macquick/specs/BuiltQuick.antt)
applies both to that success. With the stated foreign code premises
`HoldsForeign` and `IsTame`, it derives `HasQuickForm` for those exact
bytes. This includes the worker verdict, the specialized program and
the linked body. [The proof overview](../../../rattle/compiler/backend/aarch64/proofs/refinement/macquick/README.md)
follows that chain through the driver.

The input is the MIR supplied to this stage. An outer driver retry cannot
use a failed attempt to establish a Quick result. Earlier transformations,
a particular installed compiler executable and an observed Mac launch
are outside this implication.

## A real call

In the [0.4.2 identity example](../../../macos/proofs/quick/README.md)
the caller branches to the specialized copy. The native kernel checks the
specialization, pruning and actual call through a request to exit with
42. A changed origin, a changed instruction and a retry each fail a
control. This is separate evidence. It does not reconstruct the complete
driver verdict from a file, or apply the newer compiler theorem to 0.4.2.

## Evidence from 2 January 2027

All 274 targets passed in one AArch64 Linux invocation. This folder keeps
the six results used here. The selected source digests match
[df7e67728](https://github.com/parasxos/rattle-arm64/tree/df7e677289f1c25a24f3d52ded88af3fac19a783).
These digests cover only the packages listed in [the collector](../bazel.py).
The run preceded integration and used a separate candidate tree.
The subsequent large program relink test belongs to a different invocation.
Its initial comparison overlooked the relinker's spare space. The
[corrected test](../../../rattle/compiler/backend/aarch64/link/tests/src/relink.rt)
compares both relinks and checks the branch and its target independently
in all three files. The 51 linker tests passed with that correction.

From the root of a checkout containing this record, run

```sh
d=arm64-evidence/quick/quick-run
python3 -IB arm64-evidence/quick/bazel.py --snapshot "$d/outputs.json" \
    --observed "$d/observed" --reference rattle --log "$d/summary.txt"
```

Look for `"quick_gates": "passed"`. This checks saved reports against
the sources. It starts no build or kernel. [The six result lines](summary.txt)
retain the relevant labels and durations with spaces normalized.
The complete log had SHA256
`530a9c6bc4657b9ed6935e8bfe5a81c095e737b8b260600086174d75e54e44d6`.

Bazel removed two intermediate caches before the final capture.
[The earlier observation](observed/e2d216695fa7.json) retained both the
linker and code generator checks from this run. Its provisional comparison
used the older public tree. Only its observations count. The command above
checks the source digests again and requires the final passing reports.
See [how the observations are combined](../BAZEL.md#if-bazel-removes-an-antt-cache)
for the trust assumptions.
