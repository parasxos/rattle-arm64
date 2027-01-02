#!/usr/bin/env python3
"""Compile the same compiler with the native-built one, and compare every file with complete.py's.

usage: rebuild.py HOSTS COMPLETE DIR [--bundle BUNDLE]

HOSTS is a folder that hosts.py made, COMPLETE one that complete.py made with the same HOSTS, and DIR
a new folder. The target is COMPLETE's, and the whole command needs the same BUNDLE. Both compilers
that compile here come from one set of sources, so every file that they write has to be the same byte
for byte, up to the executable.

Both builds trust, together: the sources; the table's listings that AnTT prints from them; the
installed kit, which wrote the MIR that LLVM's compiler was lowered from and built the native one;
and Apple's clang, linker and codesign. The whole command's two builds also share the generated
crates of BUNDLE, the librattle_host.a with AnTT in it, the dylib, runtime and rattle-native that
Apple's tools made from these once (COMPLETE-pinned), and their sources: hosted.c, shim.c and gate.s.
The bootstrap compiler's builds share shim.c, gate.s and link.sh.
"""
import argparse
import json
from pathlib import Path
import sys

import compiler
import hosts


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("hosts", type=Path)
    parser.add_argument("complete", type=Path)
    parser.add_argument("work", type=Path)
    parser.add_argument("--bundle", type=Path)
    args = parser.parse_args()
    folder, first, work = (p.resolve() for p in (args.hosts, args.complete, args.work))
    record = json.loads((first / "manifest.json").read_text())
    target = record["target"]
    full = target == compiler.FULL
    if full and not args.bundle:
        parser.error("the whole command needs --bundle")
    built = hosts.find(folder)
    if record["made_by"]["llvm_host"] != hosts.digest(built["llvm"]):
        sys.exit("FAIL: COMPLETE was made with another compiler than HOSTS has")
    one = record["files"]
    if compiler.manifest(first, *compiler.parts(target)) != one:
        sys.exit("FAIL: COMPLETE's files aren't those of its manifest")
    compiler.build(built["native"], work, target, gen=folder / "gen",
                   bundle=args.bundle and args.bundle.resolve(),
                   pinned=first.with_name(first.name + "-pinned"))
    two = compiler.manifest(work, *compiler.parts(target))
    differ = sorted(set(one) ^ set(two)) + sorted(n for n in set(one) & set(two) if one[n] != two[n])
    if differ:
        sys.exit(f"FAIL: {len(differ)} files differ: {', '.join(differ[:20])}")
    print(f"{len(two)} files, the executable among them, are the same from both compilers")

    # Control: one constant of one crate changed, and that crate compiled again where it was.
    tree = work / ("sources" if full else "")
    objects = work / ("gen/objects" if full else "out")
    path = tree / "compiler/limits/src/flat.rt"
    old, new = "BUILDS_AFTER_UNROLLING: u32 = 4;", "BUILDS_AFTER_UNROLLING: u32 = 5;"
    text = path.read_text()
    if text.count(old) != 1:
        sys.exit(f"FAIL: control: {path.name} doesn't have the constant once")
    path.write_text(text.replace(old, new))
    compiler.again(built["native"], folder / "gen", tree, objects, "limits", full)
    now = compiler.manifest(work, *compiler.parts(target))
    changed = sorted(n for n, h in now.items() if two[n] != h)
    if not any(n.endswith(("limits.object", "limits.interface")) for n in changed):
        sys.exit("FAIL: control: a changed constant left the crate's files as they were")
    print(f"control seen, a changed constant: {', '.join(changed)} differ")
    print("PASS. Nothing here is proved.")


if __name__ == "__main__":
    main()
