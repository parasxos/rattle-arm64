#!/usr/bin/env python3
# SPDX-License-Identifier: Apache-2.0
"""Try both installed Mac kits in the assigned order. Print a local result only."""
import argparse
import json
import os
from pathlib import Path
import tempfile

from compare import trial
from freeze import CASES, HERE, MPE_COMPILER, digest, verify
from import_project import snapshot


def paths(arm64, mpe):
    drivers = {"arm64": arm64, "mpe": mpe}
    for kit, driver in drivers.items():
        if not driver.is_absolute():
            raise ValueError(f"--{kit} needs the absolute path to the kit's bin/rattle-mac")
        if not driver.is_file():
            raise ValueError(f"--{kit} does not point to a file. Check the path to bin/rattle-mac")
        if not os.access(driver, os.X_OK):
            raise ValueError(f"--{kit} is not executable. Check the kit's installation")
    if arm64.samefile(mpe):
        raise ValueError("--arm64 and --mpe select the same launcher. "
                         "Use each kit's own bin/rattle-mac path")
    return drivers


def check(arm64, mpe):
    """Check trusted installations locally, without running a driver or starting the trial."""
    drivers = paths(arm64, mpe)
    pins = verify(HERE)
    delivery = json.loads((HERE.parent / "mac-reproduction/0.4.2-delivery.json").read_bytes())
    lib = arm64.resolve().parent.parent / "libexec"
    if (not (lib / "SOURCE").is_file() or
            (lib / "SOURCE").read_text().strip() != pins["ours"]["source"] or
            delivery["source"] != pins["ours"]["source"]):
        raise ValueError("the ARM64 path must point to the 0.4.2 kit's bin/rattle-mac")
    for item in ("bin/rattle-host", "bin/rattle-mac"):
        if not (lib / item).is_file() or digest(lib / item) != delivery["installed"][item]:
            raise ValueError("the ARM64 compiler or internal launcher differs from 0.4.2")
    # A copied Homebrew wrapper can still point at an earlier installation
    # after brew upgrade removes its keg. The private kit uses relative paths.
    launcher = arm64.resolve().read_bytes()
    if launcher.startswith(b'#!/bin/bash\nPATH="') and (
            b'PATH="' + os.fsencode(lib / "tools") + b':$PATH"' not in launcher or
            b'exec "' + os.fsencode(lib / "bin/rattle-mac") + b'"' not in launcher):
        raise ValueError("the Homebrew launcher points outside this kit. Use the private 0.4.2 installer")
    other = mpe.resolve().with_name("rattle")
    if not other.is_file():
        raise ValueError("--mpe needs the MPE launcher with rattle beside it. "
                         "Check which kit command -v rattle-mac selected")
    if digest(other) != MPE_COMPILER:
        raise ValueError("the MPE compiler beside the launcher differs from 2026.12.30")
    return drivers, pins


def run(first, arm64, mpe):
    drivers, pins = check(arm64, mpe)
    order = [first, "mpe" if first == "arm64" else "arm64"]
    for kit in order:
        port = "ours" if kit == "arm64" else kit
        print(kit, "target version", pins[port]["version"], flush=True)
        with tempfile.TemporaryDirectory() as tmp:
            folder = Path(tmp)
            for name in CASES["project"][0]:
                (folder / name).write_bytes((HERE / "fixtures" / name).read_bytes())
            for expected in ("10", "12"):
                if expected == "12":
                    caller = folder / "caller.rt"
                    caller.write_bytes(caller.read_bytes().replace(b"twice(5)", b"twice(6)"))
                row = trial(port, drivers[kit], folder / "app.crates", snapshot(folder), False)
                status = row["status"]
                if status == "ran":
                    status = "pass" if row["run"]["stdout"] == expected + "\n" else "wrong output"
                print("  expected", expected, "|", status, "|", row["proof"], flush=True)
    print("After your next build, optionally add the actual choice and help used. See choice.md.")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    action = parser.add_mutually_exclusive_group(required=True)
    action.add_argument("--first", choices=["arm64", "mpe"])
    action.add_argument("--check", action="store_true", help="check the two compiler files without building")
    parser.add_argument("--arm64", required=True, type=Path)
    parser.add_argument("--mpe", required=True, type=Path)
    args = parser.parse_args()
    try:
        if args.check:
            check(args.arm64, args.mpe)
            print("Both compiler files match the trial. No build was run.")
        else:
            run(args.first, args.arm64, args.mpe)
    except (OSError, ValueError) as exc:
        parser.error(str(exc))
