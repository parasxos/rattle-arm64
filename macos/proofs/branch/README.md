# From Mac guest entry through both arms of a Quick function

Run from the checkout root with the Apple Silicon 0.4.2 kit and its packed
core proof.

```sh
kit="$(brew --prefix rattle-arm64)/libexec"
"$kit/tools/python3" -IB macos/proofs/branch/check.py --kit "$kit"
```

[main](main.rt) calls `choose` twice, adds the results and returns 42.
The [check](check.py) requires a fresh application verdict, Quick without
fallback, a matching [build record](record.json) and a valid signature.
It locates both functions by their ELF symbols and compares their bytes
across the link. [Branch.both](Branch.antt) parses the extracted `__RTEXT`
command with `MacFileEntry.section_from`. It checks the bounds and the
placement of the functions, guest entry, final call, exit patch and stubs.

## One path through the signed file

[Branch.continuous](Branch.antt) checks 263 instruction steps from
`_rat_enter` to the exit request, passing the full A64 state from one
block to the next. [Runtime.block](../Runtime.antt) checks the PC at
every step. The four modeled gate replies are additional transitions.

* The trampoline and launcher take ten steps to the ELF entry at
  `0x100020090`. [Startup](Startup.antt) follows 164 guest steps and
  four stubs of ten words each. After `sysinfo`, this Quick build scans
  the argument list, environment and auxiliary vector. The null entry
  takes the branch at `0x10002019c` to `0x1000204e0`, skipping the vDSO
  lookup.
* The proof checks that the resulting PC is `0x100020658` at `BL main`,
  SP is `0x1ffffffc0` and X27 is `0x1fc004010`. The next 36 steps cover
  that BL, 20 instructions in `main` and 15 in `choose`. Both calls
  execute the same B.NE at `0x100020070`. Its decoded successor selects
  the next block. Both returns preserve SP. The first result survives
  the second call in a stack slot.
* On return to `0x10002065c`, SP is restored and X9 is 42. The final
  13 steps include the exit patch and its whole stub. They reach
  `_rat_gate` with X8 equal to 94 (`exit_group`) and X0 equal to 42.

| X0 | B.NE successor | X9 at RET | Return PC |
| --- | --- | --- | --- |
| 0 | `0x100020074` | 17 | `0x100020020` |
| 26 | `0x10002007c` | 25 | `0x100020034` |

`Branch.both` also retains the separate callee checks, the caller example
starting at `BL main` with SP `0x200000000` and X27 `0x1ff800010`,
and the [exit stub binding](../Runtime.antt).

## Launch and gate assumptions

The slide is zero. X0 points at the stack and X1 at the launcher. Memory
holds the recorded `__rmeta` distance, one argument `x`, its path copy,
an empty environment and a null auxiliary vector. TPIDRRO_EL0 is
`0x300000000`, the key offset is 16 and its slot points to the frame at
`0x300004000`. The remaining initial state is arbitrary.

Each startup stub must reach `_rat_gate` with the expected frame, saved
X0, call number and arguments. `service` resumes at the address read
back from frame offset 152. It models the effects used on this path and
preserves the rest of the state. `sysinfo` reports 8 GiB of RAM and no
swap, `getrlimit` gives a 64 MiB soft limit, the stack probe at
`0x1fc002000` returns `-22`, and the SIGPIPE request succeeds.

The proof trusts extraction, the installed tools, the native extensions,
flat memory, instruction placement and the two local Darwin steps. It
does not derive the launch state from `LC_MAIN`, prove Quick compilation
or the C and gate implementations, or prove that macOS executes the exit.

## Controls and evidence

Two separate copies move the `sysinfo` target back one word or change
B.NE +12 to B.NE +16, skipping the subtraction. Neither copy runs. The
file reader must reject each against the original ELF. Each changed
instruction read back from disk must also cause `TypeMismatch` at
`Branch.trial` when substituted alone in `Branch.Path`. This tests the
continuous proof independently of the separate callee checks.
`Branch.both` proves that `from_launch` gives `none` for each substitution.
For 26 the changed PC also misses the expected block in the separate
callee check, so `outcome` gives `none` there.

On 1 January 2027 the [recorded run](check.txt) checked 130 modules with
the native kernel. Both roots reported no axioms and both controls
failed at the file reader and kernel as expected. The signed executable
exited with 42 and no output. Its SHA256 was
`e2cc349d5b090c46bc4e5cb4c7995548f004847a1d1bea8f7e4fe51996bab635`.
