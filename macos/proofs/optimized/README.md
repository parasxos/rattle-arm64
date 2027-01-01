# From the checked constant to an O3 exit request

Run from the checkout root with the Apple Silicon 0.4.2 kit and its packed
logic and core proof records.

```sh
kit="$(brew --prefix rattle-arm64)/libexec"
"$kit/tools/python3" -IB macos/proofs/optimized/check.py --kit "$kit"
```

Add `--match FILE` to check a file you already have. The checker requires
its pinned SHA256 before building and compares every byte with the fresh
signed file after checking. It runs only the fresh build. The Mach-O SHA256 is
`84e4b6888472838bfb983dd67de8c0711ef6aa32d415907403a76868bb0dd3df`.

[check.py](check.py) uses the [baseline project](../constant/app.crates)
unchanged. It requires the same source and verdict MIR digests as the
[baseline](../constant/record.json). It checks the entire [O3 record](record.json)
and all its file digests, including both MIR files, the compiler, ELF,
`rattle-native` linker, file checker and Mach-O. This is a strict first
attempt at `-O3 --whole-program`. A fallback, retry, thread start, missing
file check, different writer or failed signature check stops the run.

To produce the same file with the public command, use a fresh output path.

```sh
"$kit/bin/rattle-mac" macos/proofs/constant/app.crates --o3 --no-fallback -o answer
"$kit/tools/python3" -IB macos/proofs/optimized/check.py --kit "$kit" --match answer
```

## One kernel statement

`Optimized.trial` applies [joined](Optimized.antt) to the application and
core code quoted by the verdict. The two verdicts must have byte-identical
quotes and Program modules.

* [Pack](../../modes/optimised/Pack.antt) reconstructs the complete
  109-byte verdict payload and 53-byte transformed payload. The eight
  checksum bytes of each file are covered by the file digest. The original
  assigns 42 to local zero and returns a copy. The transformed function
  returns the constant directly. For both, Rattle's MIR linker and
  denotation give a frame reservation followed by the same u8 result.
* The [A64 encoder](../../../rattle/compiler/backend/aarch64/assembler/specs/Encoding.antt)
  computes `MOVZ X9, #42` and `RET`. Their eight bytes must match the
  body in the signed file and the two words used in the path. The script
  locates `app::main` by its ELF symbol and compares its bytes across
  the link. The kernel reads the extracted `__RTEXT` command and checks
  the section layout, call, exit patch and stub bounds.
* [Startup](Startup.antt) and [Runtime](../Runtime.antt) carry one A64
  state across 210 instructions, checking each PC. Ten steps from
  `_rat_enter` reach `_start` at `0x100020010`. Then 144 guest steps
  and four ten-word stubs reach `BL main` at `0x100020250` with
  SP `0x1ffffffc0` and X27 `0x1fc004010`. The last 16 steps include
  that call, both words of main, the exit sequence and all ten stub
  words. At `_rat_gate`, X8 is 94 (`exit_group`), X0 and the saved
  X0 equal the returned X9, and the exit argument is 42.

## Controls and limits

Two copies separately move the `sysinfo` branch back one instruction
and change the MOV immediate to 43. The digest check and file reader
must reject each copy. Substituting either changed word alone in the
continuous execution claim must give a kernel type mismatch. Changing
only the transformed MIR literal must also fail the joined claim.

On 1 January 2027 the native kernel checked 153 modules and accepted
`Optimized.trial` without axioms. All three substitutions failed there
with `TypeMismatch`. The two changed files failed both file checks.
The signed executable exited with 42 and no output.

The launch uses slide zero and the [baseline assumptions](../README.md#a-checked-baseline-program-returning-42).
These include one argument `x`, empty environment, null auxiliary vector,
thread pointer and frame setup and four modeled gate replies. The model
assumes flat memory, instruction placement and two local Darwin steps.
It trusts the installed tools, file extraction, the payload encoding and
native kernel extensions. This validates one translation. It does not
prove the general optimizer or linker, derive the launch from `LC_MAIN`,
verify the shim or gate implementation, or prove that macOS performs the
exit. The application verdict concerns MIR under the ARM64 Linux model.
