#!/usr/bin/env python3
# SPDX-License-Identifier: Apache-2.0
"""Link and inspect the private host. Keep all packaging and installed binaries untouched."""
import argparse
import json
from pathlib import Path
import shutil
import subprocess

from bridge import inputs, RECEIPT
from quick import FRONT


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("frozen", type=Path)
    parser.add_argument("work", type=Path, help="directory containing bridge/ and quick/")
    args = parser.parse_args()
    frozen, work = args.frozen.resolve(strict=True), args.work.resolve(strict=True)
    chain, report = inputs(frozen)
    library = work / "bridge/target/aarch64-apple-darwin/release/librattle_host.a"
    lib_digest = chain.checksum(library)
    compiler = frozen / "gen2/rattle"
    root, link = work / "candidate", work / "link"
    root.mkdir()
    link.mkdir()
    objects = root / "objects"
    shutil.copytree(frozen / "gen2/objects", objects)
    changed = {}
    for unit in chain.capture.closure(report["units"], FRONT):
        name = unit["name"]
        obj = objects / f"{name}.object"
        shutil.copyfile(work / "quick" / obj.name, obj)
        changed[name] = chain.checksum(obj)
        chain.require(changed[name] != report["outputs"]["objects/" + obj.name], f"unchanged {name}")
    imports = link / "rattle.imports"
    chain.install.run(compiler, "imports", imports, *sorted(objects.glob("*.object")), cwd=link)
    chain.require(imports.read_bytes() == (objects / imports.name).read_bytes(), "changed host imports")
    shims = objects / "antt.shims"
    host = argparse.Namespace(library=library, library_sha256=lib_digest,
                              shims=shims, shims_sha256=chain.checksum(shims))
    result = chain.link(host, root, link, compiler, frozen / "src/rattle")
    chain.require(result["writer_source"] == report["writer_source"], "writer changed")
    binary = root / "rattle"
    chain.executable(binary, chain.DEPENDENCIES)
    chain.require(subprocess.check_output([binary, "--help"]) == (frozen / "gen2/help").read_bytes(),
                  "CLI help changed")
    result.update(host=chain.checksum(binary), bytes=binary.stat().st_size, generation=RECEIPT,
                  quick=changed, rustflags=["-Ctarget-cpu=native"])
    print(json.dumps(result, indent=2, sort_keys=True))


if __name__ == "__main__":
    main()
