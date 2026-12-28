#!/usr/bin/env python3
# SPDX-License-Identifier: Apache-2.0
"""On a Mac, compile the small Rattle compiler of a source tree for ARM64 Linux with a full `rattle-host`.

    compiler.py SEED TREE BUNDLE OUT --manifest-sha256 DIGEST

TREE is a checkout of the wanted revision, and BUNDLE has its three generated sources
(macos/rebuild/REGENERATE.md). OUT is a static Linux program with the front end and the baseline generator.
bootstrap/steps.sh of TREE then builds the full compiler with it on Linux. No theorem covers either.
"""
import argparse
from concurrent.futures import FIRST_COMPLETED, ThreadPoolExecutor, wait
import os
from pathlib import Path
import sys
import tempfile

sys.dont_write_bytecode = True
MAC = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(MAC / "rebuild"), str(MAC / "optimizer")]
import seed
import install
from inputs import build, handoff


def compile_all(compiler, sources, units, objects, jobs):
    """Each crate after its dependencies, a few at once."""
    waiting, done, running = list(units), set(), {}
    with ThreadPoolExecutor(jobs) as pool:
        while waiting or running:
            for unit in [it for it in waiting if done.issuperset(it["deps"])][:jobs - len(running)]:
                waiting.remove(unit)
                running[pool.submit(install.baseline, compiler, objects, sources, unit["name"],
                                    unit["source"], unit["deps"])] = unit["name"]
            for job in wait(running, return_when=FIRST_COMPLETED).done:
                job.result()
                done.add(running.pop(job))
                print(f"{len(done)}/{len(units)} crates", flush=True)


def make(compiler, tree, bundle, manifest, out, jobs):
    build.require_mac()
    if os.path.lexists(out):
        raise ValueError(f"choose a new output: {out}")
    seed.verify_bundle(bundle, manifest)
    seed.REPO = tree
    with tempfile.TemporaryDirectory(dir=out.parent) as folder:
        work = Path(folder).resolve()
        units, _, identity = seed.materialize(bundle, work / "sources", False)
        objects = work / "objects"
        objects.mkdir()
        compile_all(compiler, work / "sources", units, objects, jobs)
        # A link that names no target is for Linux, as in bootstrap/steps.sh.
        build.run(compiler, "link", "--library-crates", build.LIBS, "--crate-name", "bootstrap", "--output",
                  work / "linked", "--unproved", *sorted(objects.glob("*.object")), cwd=work)
        (work / "linked").chmod(0o755)
        (work / "linked").rename(out)
    print(f"compiler {identity}, {len(units)} crates, SHA-256 {handoff.digest(out)}")


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    for name in ("seed", "tree", "bundle", "out"):
        parser.add_argument(name, type=Path)
    parser.add_argument("--manifest-sha256", required=True)
    parser.add_argument("--jobs", type=int, default=os.cpu_count())
    args = parser.parse_args()
    make(args.seed.resolve(strict=True), args.tree.resolve(strict=True), args.bundle.resolve(strict=True),
         args.manifest_sha256, args.out.absolute(), args.jobs)


if __name__ == "__main__":
    main()
