#!/usr/bin/env python3
# SPDX-License-Identifier: Apache-2.0
"""Recompile the host's library and front end with Quick and generation two's interfaces."""
import argparse
from pathlib import Path
import shutil

from bridge import inputs


FRONT = ("resolve", "typeck", "borrowck")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("frozen", type=Path)
    parser.add_argument("output", type=Path)
    parser.add_argument("--front", action="store_true", help="add the front end after building the library")
    args = parser.parse_args()
    frozen, work = args.frozen.resolve(strict=True), args.output.resolve()
    chain, report = inputs(frozen)
    install = chain.install
    if not args.front:
        work.mkdir(mode=0o700)
    compiler, objects = frozen / "gen2/rattle", frozen / "gen2/objects"
    part = "compiler" if args.front else "library"
    shutil.copytree(frozen / "sources" / part, work / part)
    for filename, digest in report["sources"].items():
        if filename.startswith(part + "/"):
            chain.require(chain.checksum(work / filename) == digest, f"source changed: {filename}")
    graph = {}
    units = chain.capture.closure(report["units"], FRONT if args.front else install.LIBS)
    for unit in units:
        name = unit["name"]
        graph[name] = unit["deps"]
        if not args.front or name not in install.LIBS:
            print("bodies", name, flush=True)
            install.run(compiler, "bodies", work / f"{name}.bodies", *install.interfaces(objects, graph[name]),
                        unit["source"], cwd=work)
    chain.require(len(graph) == (30 if args.front else 7), "unexpected crate graph")
    for name in graph:
        if args.front and name in install.LIBS:
            continue
        target = work / f"{name}.object"
        print("quick", name, flush=True)
        install.object_file(compiler, "quick", graph, dict.fromkeys(graph, work), name, target)
        print(name, target.stat().st_size, chain.checksum(target), flush=True)


if __name__ == "__main__":
    main()
