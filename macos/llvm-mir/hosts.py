#!/usr/bin/env python3
"""Build two compilers from the same sources: one through LLVM and one with native Rattle.

usage: hosts.py KIT ANTT DIR

KIT is an installed kit's libexec folder or its prefix, ANTT builds the table's listings, and DIR is a
new folder. The compiler is compiler/cli/bootstrap, which has the steps that compile and no prover.
DIR/llvm/program is the one that LLVM built, and DIR/native/rattle the one that the kit built.
"""
import hashlib
import json
from pathlib import Path
import re
import shutil
import subprocess
import sys
import time

import lower


def digest(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def log(text):
    print(time.strftime("%T"), text, flush=True)


def llvm_host(kit, units, work):
    server = lower.dumper(kit, work / "dumper")
    log("built the printer")
    files = lower.mir(kit, units, work / "mir")
    printed = work / "mir.txt"
    printed.write_text(lower.run([server, "print", *files], work))
    out = work / "llvm"
    out.mkdir()
    builder, modules, _ = lower.translate(printed, [str(server), "layouts", *map(str, files)], out)
    (work / "missing.tsv").write_text("\n".join(lower.inventory(builder)) + "\n")
    log("translated")
    built = lower.objects(modules, "-O1", jobs=2)
    lower.link(built, out, lower.main_of(builder, "bootstrap"))
    log("linked the LLVM host")
    return out / "program"


def native_host(kit, units, gen, work):
    project = work / "project"
    project.mkdir(parents=True)
    tree = lower.ROOT / "rattle"
    for part in ("compiler", "third_party"):
        shutil.copytree(tree / part, project / part, symlinks=True)
    shutil.copytree(gen / "build", project / "build")
    lines = [" ".join([u["name"], u["source"], *u["deps"]])
             for u in units if u["name"] not in lower.cross.LIBRARY]
    (project / "compiler.crates").write_text("\n".join(lines) + "\n")
    subprocess.run([sys.executable, "-B", lower.ROOT / "macos/bootstrap/build.py", kit,
                    project / "compiler.crates", "-o", work / "rattle", "--jobs", "2", "--any-call"],
                   check=True)
    log("built the native host")
    return work / "rattle"


def build(kit, antt, work):
    work.mkdir(parents=True)
    gen = work / "gen"
    gen.mkdir()
    lower.generate(antt, gen)
    units = lower.units_of("compiler/cli/bootstrap", generated=gen)
    hosts = {"llvm": llvm_host(kit, units, work), "native": native_host(kit, units, gen, work / "native")}
    record = {"crates": len(units), "hosts": {k: digest(v) for k, v in hosts.items()}}
    (work / "hosts.json").write_text(json.dumps(record, indent=2) + "\n")
    return hosts


def find(work):
    """The two compilers that `build` left in `work`."""
    return {"llvm": work / "llvm/program", "native": work / "native/rattle"}


if __name__ == "__main__":
    if len(sys.argv) != 4:
        sys.exit(__doc__)
    kit, antt, work = (Path(a).resolve() for a in sys.argv[1:])
    if (kit / "libexec").is_dir():
        kit = kit / "libexec"
    build(kit, antt, work)
    print("PASS: two compilers from the same sources. Nothing here is proved.")
