#!/usr/bin/env python3
# SPDX-License-Identifier: Apache-2.0
"""Time the first checked Homebrew example. Only --install changes Homebrew."""
import argparse
import json
import os
from pathlib import Path
import platform
import subprocess
import sys
import tempfile
import time

FORMULA = "parasxos/tap/rattle-arm64"


def size(folder):
    return sum(p.stat().st_size for p in folder.rglob("*")
               if not p.is_symlink() and p.is_file())


def check(prefix, work, env):
    sample = prefix / "libexec/examples/hello.rt"
    output = work / "hello"
    if not sample.is_file():
        raise ValueError("install parasxos/tap/rattle-arm64 first")
    # Keep packaged proofs. Start without any personal proof records.
    clean = {k: v for k, v in env.items() if not k.startswith(("RATTLE_", "PYTHON"))}
    clean["HOME"] = str(work)
    start = time.monotonic()
    run = subprocess.run([prefix / "bin/rattle-mac", sample, "-o", output, "--run"],
                         cwd=work, env=clean, text=True, capture_output=True, timeout=600)
    elapsed = time.monotonic() - start
    if (run.returncode or run.stdout != "Hello from ARM64\n"
            or not any(line.startswith("Program MIR checked.") for line in run.stderr.splitlines())
            or not output.is_file()):
        sys.stderr.write(run.stderr)
        raise ValueError("expected a checked program and Hello from ARM64")
    return elapsed, next((s for s in run.stderr.splitlines() if s.startswith("Proof cache reused ")), None)


def measure(install, work):
    env = os.environ.copy()
    result = dict(chip=subprocess.check_output(
        ["/usr/sbin/sysctl", "-n", "machdep.cpu.brand_string"], text=True).strip(),
        macos=platform.mac_ver()[0], load_1m=os.getloadavg()[0],
        fetch_seconds=None, install_seconds=None, install_to_result_seconds=None,
        cache_download_bytes=None, network_bytes=None)
    if install:
        installed_names = subprocess.check_output(["brew", "list", "--formula"], text=True).splitlines()
        if any(name.rsplit("/", 1)[-1] == "rattle-arm64" for name in installed_names):
            raise ValueError("Rattle is already installed. Omit --install to time only the build.")
        cache = work / "downloads-cache"
        env["HOMEBREW_CACHE"] = str(cache)
        start = time.monotonic()
        subprocess.run(["brew", "fetch", "--deps", FORMULA], env=env, stdout=sys.stderr, check=True)
        fetched = time.monotonic()
        subprocess.run(["brew", "install", FORMULA], env=env, stdout=sys.stderr, check=True)
        installed = time.monotonic()
        result.update(fetch_seconds=round(fetched - start, 3),
                      install_seconds=round(installed - fetched, 3))
    prefix = Path(subprocess.check_output(
        ["brew", "--prefix", "rattle-arm64"], text=True, env=env).strip()).resolve(strict=True)
    elapsed, reuse = check(prefix, work, env)
    if install:
        total = time.monotonic() - start
        result.update(install_to_result_seconds=round(total, 3), under_5_minutes=total < 300,
                      cache_download_bytes=size(cache / "downloads"))
    result.update(version=prefix.name, source=(prefix / "libexec/SOURCE").read_text().strip(),
                  installed_bytes=size(prefix), checked=True, proof_reuse=reuse,
                  first_result_seconds=round(elapsed, 3), under_30_seconds=elapsed < 30)
    return result


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("--install", action="store_true",
                     help="fetch and install the public formula on a Mac without Rattle, leave it installed")
    args = cli.parse_args()
    if sys.platform != "darwin" or platform.machine() != "arm64":
        cli.error("run natively on Apple Silicon")
    try:
        with tempfile.TemporaryDirectory() as tmp:
            print(json.dumps(measure(args.install, Path(tmp).resolve()), indent=2))
    except (OSError, ValueError, subprocess.SubprocessError) as error:
        cli.exit(1, f"first result: {error}\n")
