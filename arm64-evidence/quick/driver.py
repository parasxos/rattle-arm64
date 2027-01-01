#!/usr/bin/env python3
# SPDX-License-Identifier: Apache-2.0
"""Recompile the Quick driver sources against one completed Mac bootstrap generation.

Use only the generation's recorded dependency interfaces. No link, bootstrap,
cross compilation or theorem check is performed.
"""
import argparse
import hashlib
import json
from pathlib import Path
import subprocess
import tempfile

ROOT = Path(__file__).resolve().parents[2] / "rattle"
LIBRARIES = "core,os,access,heap,global,alloc,std"
SOURCES = {
    "link": "compiler/backend/aarch64/link/src/lib.rt",
    "specializing": "compiler/backend/build/specializing/src/lib.rt",
    "backend": "compiler/backend/aarch64/build/src/lib.rt",
    "shared": "compiler/backend/build/src/lib.rt",
}


def digest(path):
    with path.open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def check(compiler, generation, work):
    manifest = json.loads((generation / "generation.json").read_bytes())
    units = {unit["name"]: unit for unit in manifest["units"]}
    files = generation / "objects"
    rebuilt = {}
    for tree, source in SOURCES.items():
        name = "backend" if tree == "shared" else tree
        unit = units[name]
        if tree != "shared" and unit["source"] != source:
            raise ValueError(f"unexpected source for {name}")
        inputs = []
        for dep in unit["deps"]:
            # The common backend omits the AArch64 dependency on plain.
            if tree == "shared" and dep == "plain":
                continue
            if not dep.isidentifier():
                raise ValueError(f"invalid dependency {dep}")
            for kind in ("interface", "codegen-interface"):
                leaf = f"{dep}.{kind}"
                path = rebuilt.get(dep, files) / leaf
                if dep not in rebuilt and digest(path) != manifest["outputs"]["objects/" + leaf]:
                    raise ValueError(f"changed dependency {leaf}")
                inputs.extend(["--" + kind, path])
        folder = work / tree
        folder.mkdir()
        for kind in ("interface", "codegen-interface", "object"):
            output = folder / f"{name}.{kind}"
            options = ["--baseline"] if kind == "object" else []
            command = [compiler, kind, "--library-crates", LIBRARIES, "--crate-name", name,
                       "--threads", "2", "--output", output, *options, *inputs, source]
            subprocess.run(command, cwd=ROOT, stdin=subprocess.DEVNULL, check=True)
            actual = digest(output)
            match = actual == manifest["outputs"]["objects/" + output.name]
            print(tree, kind, actual, "matches generation" if match else "differs", flush=True)
        rebuilt[name] = folder


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--kit", required=True, type=Path)
    parser.add_argument("--generation", required=True, type=Path)
    args = parser.parse_args()
    with tempfile.TemporaryDirectory() as work:
        check(args.kit.resolve() / "bin/rattle-host", args.generation.resolve(), Path(work))


if __name__ == "__main__":
    main()
