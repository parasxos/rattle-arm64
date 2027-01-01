# Read back the signed constant

This [reader](readback.py) takes the final Mach-O as its only program
input. It recovered all 30 image fields of the [recorded kernel
check](check.txt) from a signed file on macOS 27.3. It reads no ELF,
saved MIR or linker hints. It runs neither the executable nor the kernel.

From a trusted checkout, use the 0.4.2 kit with its core proof record.
For a file you already have, run just the last command with its path.

```sh
out=$(mktemp -d)
kit="$(brew --prefix rattle-arm64)/libexec"
"$kit/bin/rattle-mac" macos/proofs/constant/app.crates -o "$out/answer" &&
  codesign --verify --strict "$out/answer" &&
  python3 -IB macos/proofs/constant/readback.py "$out/answer" --controls
```

## From file offsets to the witness

The [build record](record.json) pins all 222,876 bytes by SHA256. The
reader uses one snapshot for the digest, signing checks and extraction.
The [Mach-O helpers](../../../arm64-evidence/wc/relax/holds.py) map
unslid addresses to offsets. The symbol table locates the trampoline,
launcher pointer, gate, key and resume routine. The section table supplies
the guest code and the metadata. Decoding the launcher recovers guest
entry `0x100020040`. A branch with link calls main at `0x100020000`.

The reader finds 22 branches to consecutive inline stubs by their return
addresses. Four stubs belong to startup. The fifth follows the return
from main and branches to `_rat_gate`. The words of this path and the
six words beginning at the literal load match the recorded observations
of [ConstantGenerator.joined](ConstantGenerator.antt). The reader checks
the recorded MIR bytes against the verdict digest and looks up the
[trial's type](answer.core.antt) and its recorded result. That MIR is
evidence from the prior check. The signed file contains machine code.

## Signing and changes after writing

The [signature reader](../../../arm64-evidence/wc/macho/signature.py)
checks the ad hoc SuperBlob, CodeDirectory, flags, identifier, code limit,
executable range and every page hash. The first 221,024 bytes cover 53
full 4 KiB pages and a final 3,936 bytes. The remaining 1,852 bytes hold
the signature, including the 54 SHA256 slots. The full file digest also
covers that metadata. The signature identifies no publisher.

The [run](readback.txt) used three copies written to disk and changed
afterwards. Each failed the full digest check. Independently the witness
comparison refused a load of 43 in place of 42, and the signature reader
refused a changed identifier and a changed page hash.

## Filesystem trust

The snapshot depends on the host opening the intended file and returning
its bytes consistently. A later replacement, another process loading
different bytes, storage durability and the behavior of the loader are
outside this check.

The [original proof limits](../README.md#a-checked-baseline-program-returning-42)
still apply. This comparison trusts the checkout, transcript, Python
readers and SHA256. It adds no kernel proof of extraction, signing,
gate behavior or actual Mac execution.
