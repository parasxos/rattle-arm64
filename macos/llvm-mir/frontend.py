#!/usr/bin/env python3
"""Run the frontend of the LLVM-built compiler and of the native one on the same sources, and compare.

usage: frontend.py HOSTS DIR

HOSTS is a folder that hosts.py made, and DIR a new folder. Each compiler writes the interface, the
codegen interface and the MIR of the standard library and of the project in names/. The first two
hold what each name was resolved to, and the MIR has every call and type by its full path. Every file
has to be the same byte for byte.
"""
from pathlib import Path
import shutil
import subprocess
import sys

import hosts
import lower

HERE = Path(__file__).resolve().parent
LIBRARIES = ",".join(lower.cross.LIBRARY)
STEPS = ("interface", "codegen-interface", "mir")


def units():
    tree = lower.ROOT / "rattle"
    found = [(name, tree / f"library/{name}/src/lib.rt", list(deps))
             for name, deps in lower.cross.LIBRARY.items()]
    for name, root, deps in lower.cross.project(HERE / "names/project.crates"):
        found.append((name, root, deps))
    return found


def frontend(compiler, work, project=HERE / "names"):
    """Write what the three steps write into `work`, from a copy of `project`. Gives the compiler's
    refusal, if there is one."""
    work.mkdir()
    shutil.copytree(project, work / "names")
    for name, root, deps in units():
        below = [w for d in deps for w in ("--interface", f"{d}.interface",
                                           "--codegen-interface", f"{d}.codegen-interface")]
        # The project's paths are relative, and so the same for both, since the files record them.
        source = root if root.is_absolute() else Path("names") / root
        for step in STEPS:
            done = subprocess.run([compiler, step, "--library-crates", LIBRARIES, "--crate-name", name,
                                   "--output", f"{name}.{step}", *below, source],
                                  cwd=work, capture_output=True, text=True)
            if done.returncode:
                return f"{name} {step}: exit {done.returncode}: {done.stderr}"
    return None


def written(work):
    return {p.name: p.read_bytes() for p in work.iterdir() if p.suffix[1:] in STEPS}


def differences(first, second):
    one, two = written(first), written(second)
    return sorted(set(one) ^ set(two)) + sorted(n for n in set(one) & set(two) if one[n] != two[n])


def change(work, old, new):
    path = work / "names/app/src/main.rt"
    text = path.read_text()
    if text.count(old) != 1:
        sys.exit(f"FAIL: the control's line isn't in {path.name} once")
    path.write_text(text.replace(old, new))


def main():
    if len(sys.argv) != 3:
        sys.exit(__doc__)
    built = hosts.find(Path(sys.argv[1]).resolve())
    work = Path(sys.argv[2]).resolve()
    work.mkdir(parents=True)
    for kind, compiler in built.items():
        refusal = frontend(compiler, work / kind)
        if refusal:
            sys.exit(f"FAIL: the {kind} compiler: {refusal}")
    differ = differences(work / "llvm", work / "native")
    if differ:
        sys.exit(f"FAIL: the compilers differ in {', '.join(differ)}")
    print(f"{len(written(work / 'llvm'))} files of {len(units())} crates are the same from both compilers")

    # Controls. Two changes to one line of the project: one that resolves a name elsewhere, which the
    # comparison has to see, and one that names nothing, which both compilers have to refuse alike.
    original = HERE / "names"

    def variant(label, old, new):
        changed = work / label
        shutil.copytree(original, changed / "names")
        change(changed, old, new)
        results = {kind: frontend(compiler, changed / kind, changed / "names")
                   for kind, compiler in built.items()}
        return changed, results

    changed, results = variant("other-name", "use shapes::solid::{self, sides as faces};",
                               "use shapes::{flat::sides as faces, solid};")
    if any(results.values()):
        sys.exit(f"FAIL: the control didn't compile: {results}")
    if differences(changed / "llvm", changed / "native"):
        sys.exit("FAIL: the compilers differ on the changed project")
    seen = differences(changed / "llvm", work / "llvm")
    if "app.mir" not in seen:
        sys.exit(f"FAIL: a name that resolves elsewhere didn't change app's MIR: {seen}")
    print(f"control seen, a name that resolves elsewhere: {', '.join(seen)} changed")

    changed, results = variant("no-name", "use local::{Tile, unit};", "use local::{Tile, absent};")
    if not all(results.values()) or results["llvm"] != results["native"]:
        sys.exit(f"FAIL: a missing name wasn't refused alike: {results}")
    print(f"control refused alike, a missing name: {results['llvm'].strip().splitlines()[0]}")
    print("PASS. Nothing here is proved.")


if __name__ == "__main__":
    main()
