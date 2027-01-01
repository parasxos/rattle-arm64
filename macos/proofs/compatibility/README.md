# Replay AnTT core texts on Apple Silicon

On 1 January 2027, all [14 cases](results.tsv) gave the expected verdict
in the Mac kit's `new` kernel and in separate runs of `new` and `proved` on
ARM64 Linux. The runs used the same bytes. Each accepted eight cases,
refused two in the shared parser, refused two for missing axioms and
rejected two in the kernel.

From a checkout with the AnTT fixtures, run the Mac part with the installed kit.

```sh
python3 -B macos/proofs/compatibility/check.py --new-only \
    --checker "$(brew --prefix rattle-arm64)/libexec/bin/antt-core"
```

To check both kernels, run this on Linux with the path to its
[standalone checker](../../../antt/docs/core-checker.md).

```sh
python3 -B macos/proofs/compatibility/check.py --checker "$ANTT_CORE"
```

[check.py](check.py) invokes each kernel separately so a refusal in the
first still leaves a result from the second. It checks the kernel name,
exit status, final verdict, shown definition and its axiom list, or the
refusal kind and definition in the [fixture header](../../../antt/fixtures/README.md).
A missing allowance must name exactly the omitted axioms. A limit, a
missing input or an unavailable kernel fails the run. The Mac checker
returns status 2 for `proved`, which [requires Linux](../../../antt/crates/antt-core/src/lib.rs).

## What the cases cover

* The reader accepts a dotted name and a quoted binder. Quoting an
  existing record field does not give it a distinct name.
* The label `"07"` differs from `7`. The reader rejects `.07` and the
  unquoted level `4294967296`. Both kernels use this reader.
* Allowing `T,t,n` gives `held` the assumptions `T,t` and `stuck` only
  `n`. The same file requires all three allowances. Two distinct assumed
  numbers do not have a proof of equality by reflexivity.
* Two complete [saved prints](../../../antt/crates/antt/tests/cli_print_derived.rs)
  of derived definitions match tag `v0.3.2`, commit
  `dabc30c0432102e9c65ab1e4276ed83ab2a9376b`. Their SHA256 values are
  pinned. The checker reads each unchanged text as `input.core.antt`.
  This covers text replay only. No binary cache or old compiler was used.

## Recorded runs

The inputs came from `da454e8f33111a7c732e0e365e73a5363fd142d2`.
[results.tsv](results.tsv) records the input SHA256, flags, expectation and
three observed verdicts per case. A dash means the flag was absent.

| Host | antt-core SHA256 |
| --- | --- |
| macOS 27.3 arm64, Homebrew 0.4.2 | `c0f6ce1cc5b3f9bc7f0ae5441d4507d3ed4e3f6d1649f8fc44dc797253da5ec1` |
| Linux 7.0.14-linuxkit aarch64, local container | `3c51d66de32736aa30b05633c2ef1d619f2822a1cf2e80ef8eb9203e2da7181a` |

The Linux binary matches the [earlier fixture run](../../../arm64-evidence/dr/fixtures/README.md).
The table uses fresh results. These cases do not establish general kernel
equivalence. We did not run MPE and draw no comparison with it.
