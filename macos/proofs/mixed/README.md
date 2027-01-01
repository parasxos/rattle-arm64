# A baseline caller and an O3 callee

[The caller](main.rt) passes 21 to [the helper](helper.rt). The helper
saves its argument and return address, calls a leaf that returns the byte,
adds the saved argument and returns 42. A wrong return register can leave
the calculation correct while the program returns 21.

From a checkout on Apple Silicon with the 0.4.2 Homebrew kit, run

```sh
kit="$(brew --prefix rattle-arm64)/libexec"
"$kit/tools/python3" -IB macos/proofs/mixed/check.py --kit "$kit"
```

[The checker](check.py) uses `rattle-host object --baseline` for `app`
and `object -O3 --no-fallback` for `helper` and an [empty prelude](core.rt).
It refuses unexpected compiler notes and checks the caller and helper
prologues. The object link is explicitly `--unproved`. It passes that
image to `rattle-native --checked` and verifies the Mac signature.
[The record](record.json) pins the tools, source files, objects, image
and signed program by SHA256. The checker uses ELF symbols to locate
each function independently of branch destinations, compares their
bytes with the Mac file and takes the instruction words from that file.

## What crosses the boundary

[Mixed.checked](Mixed.antt) starts at the linked call in `_start` with
SP `0x200000000` and a distinct test value for X29. It uses the A64 decoder
and steps, checks every next PC and carries the whole state across calls.
The addresses below are unslid.

| Address | What the proof checks |
| --- | --- |
| `0x100020330` | `BL` enters baseline main and sets X30 to `0x100020334`. |
| `0x100020090` | Main saves X29 and X30 and reserves 96 bytes in total. It passes 21 in X0. |
| `0x100020000` | O3 checks 16 more bytes and saves the argument and X30, now `0x1000200b4`. |
| `0x100020060` | The leaf returns 21 in X9 to `0x100020028`. |
| `0x1000200b4` | Main receives 42 in X9, stores it, reads it back and restores its frame. |
| `0x100020334` | The runtime moves 42 to X0 and sets X8 to 94. |

X18 through X26, X28, TPIDR and the vector registers retain their
arbitrary initial values. X27 retains the stack limit. X29, X30 and
SP are restored to the frame value, caller return PC and original SP.
The same result holds with exactly 112 bytes of stack. With only 96,
the callee branches to `_overflow` before lowering SP. With 80, main
branches there after pushing its frame pair. Both paths must trap on
the actual breakpoint at `0x100020350`.

## Controls and scope

Rebuilding [the helper with two arguments](wrong.rt) and linking the
unchanged caller must produce the version error for `helper` and leave
no image. A separate control replaces `MOV X9, X2` with `MOV X0, X2`
only in the model. The helper now returns with 42 in X0 and 21 in X9.
The caller uses X9, so the exit argument is 21.

On 1 January 2027 the native kernel accepted `Mixed.boundary` with no
axioms. Substituting the incompatible return in the successful execution
claim gave `TypeMismatch`. The two-argument helper failed to link. The
signed program exited with 42 and no output on Apple Silicon.

The claim trusts the build tools, symbol and instruction extraction and
the A64 model with flat memory. It covers the indicated instructions and
stack limits for this signed program. The proof starts after startup
and stops before the exit stub. It does not derive a MIR verdict, prove
the compiler or linker, or establish that macOS enforces the stack limit.
