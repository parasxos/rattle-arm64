# One baseline verdict, two outputs

The [constant example](../../proofs/constant/main.rt) promises and returns
42. On a busy Apple M2 Max running macOS 27.3, the same private compiler
spent 4.1792 CPU seconds on two verdicts and 1.9858 on one verdict writing
both files. All three builds produced byte-identical raw MIR (115 bytes),
ELF (141,168 bytes) and signed Mac programs. All three programs returned
42 with no output.

| [January 2 run](result.json) | Wall seconds | CPU seconds |
| --- | ---: | ---: |
| Installed 0.4.2, MIR then ELF | 9.5859 | 4.2103 |
| Private compiler, MIR then ELF | 8.0652 | 4.1792 |
| Same private compiler, both together | 2.3933 | 1.9858 |

One sequential sample per row, two threads, one minute load average 184.24
at the start. Only the verdict commands are timed. Logic, application
theorem, native link and execution are outside the timer. Each verdict has
a fresh output and cache. The last two rows isolate the output change from
the private compiler's CPU specific Rust bridge. Wall time varied with
other work on the machine.

## What changed

[The patch](pair.patch) applies to a temporary copy of two CLI files. Only
the private CLI recognises the exact output name `paired.elf` as a request
for both files. It requires baseline with no hints or transformed output.
The usual `check_program`, reference checks, limits, coverage and axiom
reporting run before output. The executable writer borrows the verdict to
build the image. The raw MIR writer then consumes that same verdict.
Both calls to `Ids.with_own` remain. The test compares axiom files if
present. There were none in this example.

[The check](check.py) uses a separate theorem per compiler. The installed
compiler restores its own packed logic. The private compiler checks the
logic from source. All 11 modules have matching module, source, content
and export headers. Each kernel stamp names its own compiler. Feeding the
installed theorem to the private verdict failed with `another build of antt`
and left neither output. Both compilers refused 43 under the promise of 42
with the same diagnostic and no theorem. Each accepted ELF went through
`rattle-native --checked` and strict signature verification.

## Repeat locally

Use a trusted 0.4.2 kit, the [second generation](../../proofs/quick/README.md)
with its sibling `sources/`, and a trusted Darwin AnTT archive compatible
with its shims. This run used the archive from the
[host experiment](../../bench/host-opt/README.md), built with
`-Ctarget-cpu=native`. Its recorded digest is in [result.json](result.json).
Supply the trusted hash of your own archive if you rebuild it.

```sh
"$KIT/tools/python3" -IB macos/optimizer/first/check.py \
    "$KIT" "$FROZEN/gen2" "$BRIDGE/librattle_host.a" \
    --bridge-sha256 "$BRIDGE_SHA256"
```

`KIT` is the kit's `libexec`. The [builder](instrument.py) checks the
generation manifest, guest bytes, compiler sources and dependency hashes.
It rebuilds only the final CLI crate, reuses 222 baseline dependencies,
checks the imports and links a disposable hosted compiler. Its own link
is unproved. No release script, installed file or receipt changes.

This example has no standard library. The installed standard library proof
layers cannot be used with a changed compiler. An attempt on `hello.rt`
stopped at the build identity check for `Rattle.access.crate.items`. A
standard library comparison needs fresh proof records for the new signed
compiler. The first result target on a base Mac remains unmeasured.
