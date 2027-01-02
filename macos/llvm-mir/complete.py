#!/usr/bin/env python3
"""Produce a complete compiler through the LLVM-built one, and run it.

usage: complete.py HOSTS DIR --bundle BUNDLE --bridge BRIDGE --kit KIT [--cache CACHE]
       complete.py HOSTS DIR --target compiler/cli/bootstrap

HOSTS is a folder that hosts.py made, and DIR a new folder. The compiler that LLVM built compiles
every crate of the whole command, compiler/cli/rattle, as baseline objects, and they are linked into
DIR/out/rattle. That command then builds the project in names/ in its three build modes, and one
proved program, and refuses a false contract (proved.py). DIR/manifest.json has the SHA-256 of every
file and of what they were made from.

BUNDLE has the three generated crates (macos/rebuild), BRIDGE is a librattle_host.a that fits the
generated shims, and KIT an installed kit, for the logic. With CACHE, a second run reuses the proofs
of the standard library. With the bootstrap target, which has no optimizer and no prover, the
command that is made compiles and links the project, and refuses a link without one object.
"""
import argparse
import json
from pathlib import Path
import platform
import shutil
import subprocess
import sys

import compiler
import hosts
import lower

HERE = Path(__file__).resolve().parent
PRINTS = "18 54 26\n4 6 1 49\n"


def example(rattle, work):
    """Compile names/ and the libraries below it with `rattle`, link, and run."""
    work.mkdir()
    tree = lower.ROOT / "rattle"
    shutil.copytree(tree / "library", work / "library")
    shutil.copytree(HERE / "names", work / "names")
    units = [(name, f"library/{name}/src/lib.rt", list(deps))
             for name, deps in lower.cross.LIBRARY.items()]
    units += [(name, str("names" / root), deps)
              for name, root, deps in lower.cross.project(HERE / "names/project.crates")]
    compiler.crates(rattle, work, units, 2)
    objects = [f"out/{u[0]}.object" for u in units]
    refusal = compiler.link(rattle, work, "app", objects, "out/app")
    if refusal:
        sys.exit(f"FAIL: the example's link: {refusal}")
    said = subprocess.run([work / "out/app"], capture_output=True, text=True, timeout=60)
    if said.returncode or said.stdout != PRINTS:
        sys.exit(f"FAIL: the example: exit {said.returncode}, {said.stdout!r}")
    return objects


MODES = {"baseline": ["--baseline"], "quick": [], "o3": ["-O3"]}


def modes(rattle, writer, work):
    """Build and run names/ in each of the command's build modes."""
    work.mkdir()
    shutil.copytree(lower.ROOT / "rattle/library", work / "library")
    shutil.copytree(HERE / "names", work / "names")
    units = [f"{name}=" + ",".join([f"library/{name}/src/lib.rt", *deps])
             for name, deps in lower.cross.LIBRARY.items()]
    units += ["shapes=names/shapes/src/lib.rt,core,std", "app=names/app/src/main.rt,shapes,core,std"]
    for mode, options in MODES.items():
        subprocess.run([rattle, "build", *options, "--unproved", "--threads", "2", "--library-crates",
                        compiler.LIBRARIES, "--crate-name", "app", *units, "--output", f"{mode}.elf"],
                       cwd=work, check=True)
        subprocess.run([writer, "--image", f"{mode}.elf", "-o", mode], cwd=work, check=True)
        said = subprocess.run([work / mode], capture_output=True, text=True, timeout=60)
        if said.returncode or said.stdout != PRINTS:
            sys.exit(f"FAIL: {mode}: exit {said.returncode}, {said.stdout!r}")
        hosts.log(f"{mode}: the project prints what it says")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("hosts", type=Path)
    parser.add_argument("work", type=Path)
    parser.add_argument("--target", choices=compiler.TARGETS, default=compiler.FULL)
    for name in ("bundle", "bridge", "kit", "cache"):
        parser.add_argument(f"--{name}", type=Path)
    args = parser.parse_args()
    full = args.target == compiler.FULL
    if full and not (args.bundle and args.bridge and args.kit):
        parser.error("the whole command needs --bundle, --bridge and --kit")
    folder, work = args.hosts.resolve(), args.work.resolve()
    host = hosts.find(folder)["llvm"]
    made_by = {"llvm_host": hosts.digest(host), "macos": platform.mac_ver()[0],
               "clang": lower.run([lower.CLANG, "--version"], lower.ROOT).splitlines()[0]}
    if full:
        pinned = work.with_name(work.name + "-pinned")
        compiler.build(host, work, args.target, bundle=args.bundle.resolve(),
                       bridge=args.bridge.resolve(), pinned=pinned)
        made_by["bridge"] = hosts.digest(args.bridge)
        made_by["pins"] = json.loads((pinned / "pins.json").read_text())
        hosts.log("linked the command")
        rattle, writer = work / "out/rattle", pinned / "rattle-native"
        modes(rattle, writer, work / "modes")
        cache = args.cache.resolve() if args.cache else work / "cache"
        subprocess.run([sys.executable, "-B", HERE / "proved.py", rattle, writer,
                        args.kit.resolve() / ("libexec" if (args.kit / "libexec").is_dir() else ""),
                        work / "proved", cache], check=True)
        files = compiler.manifest(work, *compiler.parts(args.target))
        ran = compiler.manifest(work, "modes")
        ran = {n: h for n, h in ran.items() if not n.startswith("modes/library/")}
        for name in ("app.rt", "program.mir", "app.elf", "app"):
            ran[f"proved/true/{name}"] = hosts.digest(work / "proved/true" / name)
    else:
        units = compiler.build(host, work, args.target, gen=folder / "gen")
        made_by.update({"link.sh": hosts.digest(compiler.LINK),
                        "shim.c": hosts.digest(compiler.LINK.parent / "shim.c"),
                        "gate.s": hosts.digest(compiler.LINK.parent / "gate.s")})
        hosts.log("linked the compiler")
        rattle = work / "out/rattle"
        objects = example(rattle, work / "example")
        # Control: the compiler it made refuses to link the example without one of its objects.
        refusal = compiler.link(rattle, work / "example", "app",
                                [o for o in objects if not o.endswith("/shapes.object")], "out/without")
        if not refusal:
            sys.exit("FAIL: control: a link without one of the objects succeeded")
        print(f"control refused, a link without one object: {refusal.strip().splitlines()[0][:160]}")
        files = compiler.manifest(work, *compiler.parts(args.target))
        ran = compiler.manifest(work, "example/out")
    record = {"proved": False, "target": args.target, "made_by": made_by, "files": files, "ran": ran}
    (work / "manifest.json").write_text(json.dumps(record, indent=2) + "\n")
    print(f"PASS: {len(files)} files of the build and {len(ran)} of its runs are in the manifest. "
          "Nothing here is proved about this compiler.")


if __name__ == "__main__":
    main()
