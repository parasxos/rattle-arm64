# Two returns from a linked local function

Run from the checkout root with the Apple Silicon 0.4.2 kit and its packed
core proof.

```sh
kit="$(brew --prefix rattle-arm64)/libexec"
"$kit/tools/python3" -IB macos/proofs/branch/check.py --kit "$kit"
```

[main](main.rt) calls the same function twice. The signed program adds both
results and exits with 42. The [check](check.py) requires a fresh Quick
application verdict with no fallback, a matching [build record](record.json),
a valid signature and identical bytes for both functions across the link.
It locates each function by its ELF symbol before reading the Mach-O.

[Branch.both](Branch.antt) parses the extracted `__RTEXT` command with
`MacFileEntry.section_from`. It checks the section address, offset, length
including inline stubs, segment and file bounds, and the placement of
`main`, `choose`, the final call in `_start` and the exit patch and stub.

Both calls use the same [A64 steps](../Runtime.antt) and the same branch
word at unslid PC `0x100020070`. The decoder's successor PC selects the
next block. Every word must be reached at its own address.

| X0 | B.NE successor | X9 at RET | Return PC |
| --- | --- | --- | --- |
| 0 | `0x100020074` | 17 | `0x100020020` |
| 26 | `0x10002007c` | 25 | `0x100020034` |

The proof checks each return with the stack pointer unchanged. It also
runs the caller from the last BL in `_start`, passing the full state through
both calls and the stack spill. At `0x10002065c` the original stack pointer
is restored and X9 is 42. Continuing through the patch and stub reaches
`_rat_gate` with X8 equal to 94 and X0 equal to 42.

The negative control changes B.NE +12 to B.NE +16 in a copy, skipping
the subtraction. The file reader must reject it against the original ELF.
For 26 the changed PC misses the expected block, so `outcome` gives `none`.
The native kernel must also refuse the unchanged proof at `Branch.trial`
with `TypeMismatch`. The changed copy never runs.

On 1 January 2027 the native kernel checked 129 modules with no axioms
at the root. Both refusals passed. The signed executable exited with 42
and no output. Its SHA256 was
`e2cc349d5b090c46bc4e5cb4c7995548f004847a1d1bea8f7e4fe51996bab635`.

This example trusts extraction, the installed tools and the native checker
extensions. The caller proof uses slide zero, SP `0x200000000`, X27
`0x1ff800010`, flat memory and the two local Darwin steps. It assumes
startup reached the BL. It leaves the general file witness, Quick
compilation, gate behavior and process execution outside the theorem.
