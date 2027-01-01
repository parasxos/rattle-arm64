#!/usr/bin/env python3
# SPDX-License-Identifier: Apache-2.0
"""Run the SQLite callback host with the native compiler from a Mac kit."""
import argparse
from pathlib import Path
import shutil
import subprocess
import tempfile

from build import cross, library

HERE = Path(__file__).resolve().parent / "callbacks"


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--kit", required=True, type=Path, help="Mac kit with Darwin library adapters")
    kit = parser.parse_args().kit.resolve(strict=True)
    native = argparse.Namespace(compiler=kit / "bin/rattle-host", library=kit / "share/rattle/library",
                                image=None, mode="--baseline")
    with tempfile.TemporaryDirectory(prefix="sqlite callbacks ") as tmp:
        work = Path(tmp).resolve()
        source = HERE / "samples.crates"
        subprocess.run(cross.command(native, source, work), cwd=work, check=True, timeout=300)
        out = work / "lib"
        library(source, [], work / "image.s", "samples", out, dylib=True, explicit_start=True, contain=True)
        primary = out / "libsamples.dylib"
        spare = work / "spare.dylib"
        shutil.copyfile(primary, spare)
        host = work / "host"
        subprocess.run(["/usr/bin/xcrun", "clang", "-std=c11", "-Wall", "-Wextra", "-Werror",
                        "-O2", HERE / "host.c", f"-I{out}", "-lsqlite3", "-o", host], check=True)
        run = subprocess.run([host, primary, spare], cwd=work, capture_output=True, text=True, timeout=10)
        if run.returncode or run.stdout != "callbacks passed\n" or run.stderr.count("index out of bounds") != 2:
            raise SystemExit(f"FAIL host status {run.returncode}\n{run.stdout}{run.stderr}")
        print("PASS SQLite callback from a pthread, two guest panics, one spare, teardown")


if __name__ == "__main__":
    main()
