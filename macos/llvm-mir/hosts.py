#!/usr/bin/env python3
"""Build the same compiler three times: through LLVM, and with the kit's Rattle twice.

usage: hosts.py KIT ANTT DIR

KIT is an installed kit's libexec folder or its prefix, ANTT builds the table's listings, and DIR is a
new folder. The compiler is compiler/cli/bootstrap, which has the steps that compile and no prover.
DIR/llvm/program is the one that LLVM built from the MIR, with clang -O1. DIR/native/rattle is the
kit's build with baseline objects, and DIR/o3/rattle the kit's build with -O3.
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


def o3_host(kit, units, project, work):
    """The same crates with the kit's -O3, from the copy of the sources that the baseline build used."""
    work.mkdir()
    rattle = kit.parent / "bin/rattle"
    tree = lower.ROOT / "rattle"
    words = [f"{n}=" + ",".join([str(tree / "library" / n / "src/lib.rt"), *deps])
             for n, deps in lower.cross.LIBRARY.items()]
    words += [f"{u['name']}=" + ",".join([u["source"], *u["deps"]])
              for u in units if u["name"] not in lower.cross.LIBRARY]
    subprocess.run([rattle, "build", "-O3", "--unproved", "--threads", "2",
                    "--library-crates", ",".join(lower.cross.LIBRARY), "--crate-name", "bootstrap",
                    *words, "--output", work / "rattle.elf"], cwd=project, check=True)
    subprocess.run([kit / "bin/rattle-native", "--image", work / "rattle.elf", "-o", work / "rattle"],
                   check=True)
    log("built the -O3 host")
    return work / "rattle"


# How each compiler was built. What it writes for a program is the same whatever this says.
MODES = {"llvm": "clang -O1 on LLVM IR lowered from the compiler's MIR",
         "native": "the kit, baseline objects", "o3": "the kit, -O3"}


def build(kit, antt, work):
    work.mkdir(parents=True)
    gen = work / "gen"
    gen.mkdir()
    lower.generate(antt, gen)
    units = lower.units_of("compiler/cli/bootstrap", generated=gen)
    hosts = {"llvm": llvm_host(kit, units, work), "native": native_host(kit, units, gen, work / "native"),
             "o3": o3_host(kit, units, work / "native/project", work / "o3")}
    record = {"crates": len(units), "hosts": {k: digest(v) for k, v in hosts.items()}, "modes": MODES}
    (work / "hosts.json").write_text(json.dumps(record, indent=2) + "\n")
    return hosts


def find(work):
    """The three compilers that `build` left in `work`."""
    return {"llvm": work / "llvm/program", "native": work / "native/rattle", "o3": work / "o3/rattle"}


if __name__ == "__main__":
    if len(sys.argv) != 4:
        sys.exit(__doc__)
    kit, antt, work = (Path(a).resolve() for a in sys.argv[1:])
    if (kit / "libexec").is_dir():
        kit = kit / "libexec"
    build(kit, antt, work)
    print("PASS: three compilers from the same sources. Nothing here is proved.")
