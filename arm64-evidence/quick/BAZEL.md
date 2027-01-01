# Check an existing Quick proof run

[The collector](bazel.py) reads six Bazel targets. It starts no build and
does no kernel replay. Use the original Rattle workspace with its
`bazel-bin` and `bazel-testlogs`, the log of that same invocation and
an independent, trusted checkout of the intended source revision. The
run must have used the AArch64 proof configuration.

```sh
tool=arm64-evidence/quick/bazel.py
tmp=$(mktemp -d)
python3 -IB "$tool" --collect "$workspace" > "$tmp/quick.json"
python3 -IB "$tool" --snapshot "$tmp/quick.json" --reference rattle --log "$log"
```

For a workspace inside a running container, the collection step alone can
instead run with its working directory set to the Rattle root inside it.

```sh
docker exec -i -w "$workspace" "$container" python3 -IB - --collect . \
    < "$tool" > "$tmp/quick.json"
```

The second command prints a verdict and each exact test label. A passing
`test.xml` alone leaves the result open. The test log must identify the
same target, and the Bazel log must include its final `PASSED` line.
Cached successes count. A reported failure takes precedence over a pass.

| Exit | Verdict | Meaning |
| --- | --- | --- |
| 0 | passed | All six gates agree with the reference and share one kernel stamp. |
| 1 | failed | At least one selected test or proof action failed. |
| 2 | incomplete | Some evidence is missing, invalid, stale or inconsistent. |

Only interpret the exit code with a complete JSON verdict. During a run,
collect again after the missing targets finish. The `checked` field lists
the selected public exports and generated goals found in the AnTT caches.

| Test | Required evidence |
| --- | --- |
| link | Both successful branches establish `body` and `succeeds`. The two writers have body goals. |
| codegen | The return of `link_with` carries the link into `IsLinkOf`. |
| specialized | The driver supplies `AreBuiltFast` and `items_are_built_fast`. |
| specializing | Both build functions have Quick return goals. `HasFastForm` ties the objects to the same bytes. |
| backend | The AArch64 Quick stage has separate `quick` and `fresh` return goals. |
| macquick | `quick_of_success` uses that same successful result for `HasQuickForm` and no retries. The Quick theorems and `BuiltBeside` must be present. |

The collector hashes the selected packages' BUILD files, Rattle and AnTT
sources, their overlay layers and the shared overlay rule before and
after reading the outputs. It checks key clauses in the source, nonempty
contracts, theorem and typing files, and the selected modules' AnTT seals,
names and empty lists of holes, axioms and assumptions. It rejects outputs
older than those sources. Recreated timestamps can invalidate this check.

Trust the reference, the collector and its snapshot, the Bazel workspace
and cache, the toolchain and the association of the log with the run.
The seals detect corruption. They do not authenticate the producer.
The selected hashes do not cover every dependency. A pass concerns
[one successful Quick attempt](../../rattle/compiler/backend/aarch64/proofs/refinement/macquick/README.md)
under its premises. It proves nothing about an installed release, a
fallback generator or an actual macOS launch.

Run parser controls with `python3 -IB arm64-evidence/quick/test_bazel.py`.
