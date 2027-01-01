#!/usr/bin/env python3
# SPDX-License-Identifier: Apache-2.0
"""Build a private Mac kit from v0.4.2 with fixed paths and compiler date."""
import argparse
from concurrent.futures import ThreadPoolExecutor
import json
import os
from pathlib import Path
import runpy
import shutil
import subprocess
import sys
from types import SimpleNamespace

sys.path.insert(0, str(Path(__file__).resolve().parent))
import check
from check import COMMIT, HERE, RECIPE, digest, require

PLAN = HERE / "rebuild-2027-01-01.json"
FOLDER = Path("/private/tmp/rattle-0.4.2-rebuild")
ROOT = HERE.parents[1]


def prepare(inputs):
    pinned = json.loads(PLAN.read_text())["fixed_host"]
    require(pinned["workspace"] == str(FOLDER), "Unexpected build directory")
    compiler = ROOT / "macos/package/dev/host/compile.py"
    require(digest(compiler) == pinned["compiler_script_sha256"], "Unexpected host build script")
    require(shutil.disk_usage(FOLDER.parent).free >= 30 << 30, "Need 30 GiB free")
    subprocess.run([sys.executable, "-IB", HERE / "check.py", "--inputs", inputs, "--host",
                    "--generation-tools"], check=True)
    subprocess.run([sys.executable, "-IB", HERE / "toolchain.py"], check=True)
    out = FOLDER
    out.mkdir(mode=0o700)
    src = out / "src"
    subprocess.run(["git", "clone", "--no-checkout", "--local", ROOT, src], check=True)
    subprocess.run(["git", "-C", src, "checkout", "--detach", COMMIT], check=True)
    require(not subprocess.check_output(["git", "-C", src, "status", "--porcelain"]),
            "Expected a clean checkout")
    require(digest(src / RECIPE) == check.expected()["sha256"][RECIPE], "Unexpected tagged builder")
    # Keep the tagged checkout clean. Only the script selecting the build path changes.
    dev = (src / RECIPE).parent
    shutil.copytree(dev / "host", out / "tools/host")
    shutil.copyfile(dev / "driver_files.py", out / "tools/driver_files.py")
    shutil.copyfile(compiler, out / "tools/host/compile.py")
    shutil.copytree(inputs / "vendor", out / "vendor")
    args = SimpleNamespace(out=out, version="0.4.2", jobs=4, vendor=out / "vendor",
                           **{name: (inputs / name).resolve(strict=True)
                              for name in ("kit", "bundle", "antt", "notices")})
    builder = runpy.run_path(str(src / RECIPE))
    builder["check_inputs"](vars(args))
    (out / "commit").write_text(COMMIT + "\n")
    return args, builder, str(pinned["source_date_epoch"])


def build(args, builder, epoch):
    out = args.out
    steps = builder["steps"](args, COMMIT)
    name, command, options = steps[5]
    require(name == "06-compile" and steps[9][0] == "10-seed", "Unexpected recipe")

    def fixed_host():
        words = command()
        require(words[2] == out / "src/macos/package/dev/host/compile.py", "Unexpected compiler")
        return [*words[:2], out / "tools/host/compile.py", *words[3:], "--repository", out / "src",
                "--fixed-workdir"]

    steps[5] = name, fixed_host, {**options, "env": {"SOURCE_DATE_EPOCH": epoch}}
    # The bootstrap depends only on the tagged source, the seed and the bundle.
    # Run it beside the two generations. Both must succeed before packaging the base.
    run, log = builder["run"], out / "log"
    with ThreadPoolExecutor(max_workers=1) as pool:
        base = pool.submit(run, steps[9:10], log)
        run(steps[:9], log)
        base.result()
    run(steps[10:], log)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--inputs", type=Path, required=True)
    args = parser.parse_args()
    require(not os.path.lexists(FOLDER), f"Move the previous output away first: {FOLDER}")
    build(*prepare(args.inputs.resolve(strict=True)))
    subprocess.run([sys.executable, "-IB", HERE / "compare_fixed.py", FOLDER], check=True)


if __name__ == "__main__":
    try:
        main()
    except (OSError, ValueError, subprocess.CalledProcessError) as error:
        raise SystemExit(f"reproduce: {error}")
