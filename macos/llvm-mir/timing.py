#!/usr/bin/env python3
"""Time the three compilers that hosts.py built, on the same work.

usage: timing.py HOSTS DIR [--rounds N] [--graph [--bundle BUNDLE]] [--note TEXT]

HOSTS is a folder that hosts.py made, and DIR a new folder. Each compiler compiles and links each
program in workloads/, and in each round with --graph the compiler too: the whole command's objects with
BUNDLE, the generated crates of macos/rebuild, and the bootstrap compiler without it. The three take
turns, and which goes first changes from round to round. Every file that they write has to be the same.
DIR/times.json has how each was built, every time, the load at the start and end of each round, and
what the compilers said about fallbacks.
Run it on a quiet Mac: times taken under load say nothing.
"""
import argparse
import hashlib
import json
import os
from pathlib import Path
import platform
import shutil
import statistics
import subprocess
import sys
import time

import compiler
import hosts
import lower

HERE = Path(__file__).resolve().parent
PROGRAMS = ("arithmetic", "map", "matrix")


def libraries(built, work):
    tree = lower.ROOT / "rattle"
    work.mkdir(parents=True)
    shutil.copytree(tree / "library", work / "library")
    shutil.copytree(HERE / "workloads", work / "workloads")
    units = [(name, f"library/{name}/src/lib.rt", list(deps))
             for name, deps in lower.cross.LIBRARY.items()]
    compiler.crates(built, work, units, 1)
    return units


def program(built, work, units, name, round_):
    """Compile and link one workload into a folder of its own, and time it."""
    out = work / f"round{round_}" / name
    out.mkdir(parents=True)
    below = [w for u in units for w in ("--interface", f"out/{u[0]}.interface",
                                        "--codegen-interface", f"out/{u[0]}.codegen-interface")]
    common = ["--library-crates", compiler.LIBRARIES, "--crate-name", name]
    relative = out.relative_to(work)
    said, start = "", time.monotonic()
    for kind in compiler.KINDS:
        options = ["--baseline"] if kind == "object" else []
        done = subprocess.run([built, kind, *common, "--output", relative / f"{name}.{kind}", *options,
                               *below, f"workloads/{name}.rt"], cwd=work, check=True,
                              capture_output=True, text=True)
        said += done.stderr
    objects = [f"out/{u[0]}.object" for u in units] + [str(relative / f"{name}.object")]
    refusal = compiler.link(built, work, name, objects, str(relative / name))
    if refusal:
        sys.exit(f"FAIL: {name}: {refusal}")
    return time.monotonic() - start, said, out


def files(folder):
    return {p.name: hashlib.sha256(p.read_bytes()).hexdigest() for p in sorted(folder.iterdir())}


def compile_compiler(built, order, folder, work, bundle, record):
    """Time each host over the compiler's crates, check that they wrote the same, and delete it all."""
    target = compiler.FULL if bundle else compiler.BOOTSTRAP
    record["graph"] = target + ", 2 crates at once"
    written = "gen/objects" if bundle else "out"
    got = {}
    for kind in order:
        graph = work / f"graph-{kind}"
        if bundle:
            graph.mkdir()
            compiler.full("sources", bundle.resolve(), graph / "sources")
            start = time.monotonic()
            compiler.full("objects", built[kind], graph / "sources", graph / "gen")
        else:
            start = time.monotonic()
            compiler.build(built[kind], graph, target, gen=folder / "gen")
        record["times"].setdefault("compiler", {}).setdefault(kind, []).append(time.monotonic() - start)
        got[kind] = compiler.manifest(graph, written)
        shutil.rmtree(graph)
    if any(m != got["llvm"] for m in got.values()):
        sys.exit("FAIL: the compiler: they wrote different files")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("hosts", type=Path)
    parser.add_argument("work", type=Path)
    parser.add_argument("--rounds", type=int, default=5)
    parser.add_argument("--graph", action="store_true", help="time the compiler too")
    parser.add_argument("--bundle", type=Path)
    parser.add_argument("--note", help="kept in times.json, such as why there are fewer rounds")
    args = parser.parse_args()
    folder, work = args.hosts.resolve(), args.work.resolve()
    built = hosts.find(folder)
    work.mkdir(parents=True)
    processor = subprocess.run(["sysctl", "-n", "machdep.cpu.brand_string"],
                               capture_output=True, text=True, check=True).stdout.strip()
    record = {"note": args.note, "processor": processor, "macos": platform.mac_ver()[0], "rounds": [],
              "mode": "unproved, baseline objects, one thread, no cache of the compiler's own",
              "build_modes": hosts.MODES,
              "warm": "each compiler has built the libraries once before the first round",
              "hosts": {k: hosts.digest(v) for k, v in built.items()},
              "times": {}, "fallbacks": {}, "output": {}}
    units = {k: libraries(v, work / k) for k, v in built.items()}
    differ = [k for k in built if files(work / k / "out") != files(work / "llvm/out")]
    if differ:
        sys.exit(f"FAIL: the libraries differ from {differ[0]}'s")
    for round_ in range(args.rounds):
        turn = round_ % len(built)
        order = list(built)[turn:] + list(built)[:turn]
        load = os.getloadavg()
        for name in PROGRAMS:
            written = {}
            for kind in order:
                taken, said, out = program(built[kind], work / kind, units[kind], name, round_)
                record["times"].setdefault(name, {}).setdefault(kind, []).append(taken)
                record["fallbacks"].setdefault(kind, []).extend(
                    line for line in said.splitlines() if "fall" in line or "gave up" in line)
                written[kind] = files(out)
                ran = subprocess.run([out / name], capture_output=True, text=True, check=True)
                if record["output"].setdefault(name, ran.stdout) != ran.stdout:
                    sys.exit(f"FAIL: {name} printed something else")
            if any(w != written["llvm"] for w in written.values()):
                sys.exit(f"FAIL: {name}: the compilers wrote different files")
        if args.graph:
            compile_compiler(built, order, folder, work, args.bundle, record)
        record["rounds"].append({"order": order, "load_start": load, "load_end": os.getloadavg()})
        (work / "times.json").write_text(json.dumps(record, indent=2) + "\n")
        hosts.log(f"round {round_ + 1}/{args.rounds}")
    for name, by in record["times"].items():
        median = {k: statistics.median(v) for k, v in by.items()}
        spread = {k: f"{median[k]:.2f} ({min(v):.2f} to {max(v):.2f})" for k, v in by.items()}
        ratios = ", ".join(f"llvm/{k} {median['llvm'] / median[k]:.2f}" for k in ("native", "o3"))
        print(f"{name}: " + ", ".join(f"{k} {v} s" for k, v in spread.items()) + f", {ratios}")
    for i, r in enumerate(record["rounds"]):
        start, end = r["load_start"][0], r["load_end"][0]
        print(f"round {i + 1}: load {start:.1f} at the start, {end:.1f} at the end")

    # Control: one workload changed for one compiler has to show as files that differ.
    path = work / "llvm/workloads/matrix.rt"
    path.write_text(path.read_text().replace("const SIZE: usize = 320;", "const SIZE: usize = 321;"))
    changed = program(built["llvm"], work / "llvm", units["llvm"], "matrix", "control")[2]
    if files(changed) == files(work / "native/round0/matrix"):
        sys.exit("FAIL: control: a changed workload gave the same files")
    print("control seen, a changed workload: the files differ")
    print("PASS. Nothing here is proved.")


if __name__ == "__main__":
    main()
