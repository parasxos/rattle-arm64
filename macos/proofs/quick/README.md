# From Quick objects to the exit request

One program returns 42 directly. The other passes 42 to a generic function.
If a compiler replaced both programs with a constant, checking the exit
status would miss the difference. Here the second file must actually call
the byte specialization and return through it.

Use the 0.4.2 Homebrew kit with the packed core proof and a trusted
[0.4.2 rebuild](../../../community/mac-reproduction/REBUILD.md). Set
`out` to the build output containing `gen2` and `sources`. The current
checkout can be ahead of the release. The diagnostic reads the version
of the linker and specializer that produced that generation.

```sh
kit="$(brew --prefix rattle-arm64)/libexec"
"$kit/tools/python3" -IB macos/proofs/quick/check.py --kit "$kit" --generation "$out/gen2"
```

Add `--case constant` or `--case identity` to select one program.

| Example | Instructions from the launcher to the exit request | Application object |
| --- | ---: | --- |
| [Same source as baseline](../constant/main.rt) | 230 | 91 bytes with one definition |
| [Generic identity](../../modes/quick/main.rt) | 242 | 222 bytes with a relocation to a second definition |

## Which bytes came from the linker?

[The check](check.py) requires a first Quick attempt with no fallback,
the matching [constant](record.json) or [identity](../../modes/quick/record.json)
receipt, the native file check and a valid signature. It compares all eight
input and output digests. Both programs exited with 42 and no output on
1 January 2027 on Apple Silicon.

[The replay](objects.py) pins the second compiler generation and compares
its guest code and data with the installed compiler. It uses the original
verdict MIR and optimization hints. In a private build of the diagnostic
driver, [the linker](capture.rt) serializes the objects at entry, decodes
them, links them again and continues with the original objects. Both
links must reproduce the checked ELF byte for byte. The transformed MIR
must also match. Each list has [four pinned objects](objects.json).
The last three match across the two examples. The deserializer refused
a changed first byte in each object.

This measures a separate replay. It trusts the instrumentation and the
object reader. Equality of the images cannot establish that the original
compiler used this particular sequence of objects.

## What the kernel checked

[Answer](Answer.antt) connects the baseline source's quoted application
and core to the two Quick MIR payloads, excluding their checksum bytes.
The program assigns 42 and returns a copy. Both representations have the
same result under Rattle's denotation. The two words at byte 29 in the
first object match the A64 encoding of `MOVZ X9, #42` and `RET`, and the
words in the signed file.

[Identity](Identity.antt) checks the call placeholder, relocation offset
and target ID against the definition of `app::identity`. Its three words
start at byte 140 in the object. The linked call advances six words to
that body. The [specialization proof](../../modes/quick/Specialized.antt)
checks the packed generic and caller and the copy for every byte input.

Both statements use [the same entry and exit checks](Shared.antt).
They parse the extracted text command, follow the [startup](../branch/Startup.antt)
including four modeled replies, execute the application and check that
the exit request carries 42 in X0 and in the saved frame. Both roots
passed the native kernel with no axioms. The kernel refused an object
that loads 43 and one that copies X1 instead of X0, even when the
signed file and requested result stayed unchanged.

The claims assume the packed field interpretation, file and symbol
extraction, instruction placement, flat memory, the launch state,
thread register and four host replies. They stop at the request to
exit. They do not prove macOS behavior or recover the general compiler's
[internal specialization witness](../../../rattle/compiler/backend/aarch64/proofs/refinement/macquick/README.md)
from a released executable.
