#!/usr/bin/env python3
# SPDX-License-Identifier: Apache-2.0
"""Compile and link compiler/cli/rattle, the whole command, with one of the two compilers of hosts.py.

usage: full.py sources BUNDLE TREE
       full.py objects COMPILER TREE OUT
       full.py pin GENERATION BRIDGE PINNED
       full.py link COMPILER GENERATION PINNED OUT

BUNDLE has the three generated crates (macos/rebuild), and TREE is a new copy of the sources with
them. The objects are baseline ones. macos/hosted does the steps, and this file only says which
compiler runs them. AnTT, the prover, is Rust code behind a bridge, which isn't built here: BRIDGE is
a librattle_host.a that fits the generated shims. Apple's tools make the dylib from it and the runtime
that binds it, once, and both builds use them.
"""
import argparse
from pathlib import Path
import subprocess
import sys

HERE = Path(__file__).resolve().parent
sys.path[:0] = [str(HERE.parent / "hosted"), str(HERE.parent)]
JOBS = 2


def main():
    if len(sys.argv) < 2:
        sys.exit(__doc__)
    step, paths = sys.argv[1], [Path(a).resolve() for a in sys.argv[2:]]
    import relink
    if step == "sources":
        bundle, tree = paths
        subprocess.run([sys.executable, "-B", "-c", relink.MATERIALIZE, relink.MAC, bundle, tree], check=True)
    elif step == "objects":
        import generations
        compiler, tree, out = paths
        units = generations.capture.plan(tree)
        print(f"{len(units)} crates", flush=True)
        relink.compile_crates(compiler, tree, units, out, JOBS)
    elif step == "pin":
        generation, bridge, pinned = paths
        relink.pin(argparse.Namespace(generation=generation, bridge=bridge, pinned=pinned))
    elif step == "link":
        compiler, generation, pinned, out = paths
        relink.link(argparse.Namespace(generation=generation, pinned=pinned, output=out), compiler)
    else:
        sys.exit(__doc__)


if __name__ == "__main__":
    main()
