#!/usr/bin/env python3
# SPDX-License-Identifier: Apache-2.0
"""Compile just the changed CLI and link it with the original hosted compiler dependencies."""
import argparse
import json
from pathlib import Path
import shutil
import subprocess
import sys

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parents[1] / "proofs/quick"))
from objects import GENERATION, REVISION, replay


def require(condition, message):
    if not condition:
        raise ValueError(message)


def tool(kit, generation, bridge, work, bridge_sha):
    manifest = generation / "generation.json"
    require(replay.digest(manifest) == GENERATION, "need the recorded 0.4.2 second generation")
    require((kit / "SOURCE").read_text().strip() == REVISION, "need the 0.4.2 installed compiler")
    record = json.loads(manifest.read_text())
    compiler = kit / "bin/rattle-host"
    original = generation / "rattle"
    size = record["verified"]["text_size"]
    require(replay.digest(original) == record["outputs"]["rattle"]
            and replay.guest(compiler, size) == replay.guest(original, size),
            "installed compiler and generation differ")
    units = record["units"]
    main = units[-1]
    require(main["name"] == "rattle", "unexpected root crate")
    folder = work / "src"
    src = Path(main["source"]).parent
    for name, digest in record["sources"].items():
        if not Path(name).is_relative_to(src):
            continue
        target = folder / Path(name).relative_to(src)
        target.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(generation.parent / "sources" / name, target)
        require(replay.digest(target) == digest, f"source changed: {name}")
    subprocess.run(["/usr/bin/patch", "-s", "-p1", "-F0", "-i", HERE / "pair.patch"],
                   cwd=folder, stdin=subprocess.DEVNULL, check=True)

    def verified(name):
        path = generation / "objects" / name
        require(replay.digest(path) == record["outputs"]["objects/" + name],
                f"generation object differs: {name}")
        return path

    def run(*cmd):
        subprocess.run(cmd, check=True, cwd=work, stdin=subprocess.DEVNULL)

    flags = ["--library-crates", replay.LIBS, "--crate-name", "rattle", "--threads", "2"]
    deps = []
    for dep in main["deps"]:
        deps.extend(["--interface", verified(dep + ".interface"),
                     "--codegen-interface", verified(dep + ".codegen-interface")])
    run(compiler, "object", *flags, "--output", "rattle.object", "--baseline",
        *deps, folder / Path(main["source"]).name)
    objects = work / "objects"
    objects.mkdir()
    for name in [unit["name"] + ".object" for unit in units[:-1]] + ["antt.shims", "rattle.imports"]:
        shutil.copyfile(verified(name), objects / name)
    (work / "rattle.object").rename(objects / "rattle.object")
    sys.path.insert(0, str(HERE.parents[1] / "hosted"))
    import generations
    shims = objects / "antt.shims"
    args = argparse.Namespace(library=bridge, library_sha256=bridge_sha,
                              shims=shims, shims_sha256=record["outputs"]["objects/antt.shims"])
    imports = work / "rattle.imports"
    generations.install.run(compiler, "imports", imports, *sorted(objects.glob("*.object")), cwd=work)
    require(imports.read_bytes() == (objects / imports.name).read_bytes(), "changed host imports")
    linked = generations.link(args, work, work, compiler, generation.parent / "sources")
    require(linked["writer_source"] == record["writer_source"], "writer changed")
    require(linked["link"]["descriptor"] == record["link"]["descriptor"], "changed import descriptor")
    generations.executable(work / "rattle", generations.DEPENDENCIES)


if __name__ == "__main__":
    tool(*(Path(word).resolve(strict=True) for word in sys.argv[1:5]), sys.argv[5])
