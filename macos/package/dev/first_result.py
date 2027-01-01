#!/usr/bin/env python3
# SPDX-License-Identifier: Apache-2.0
"""Time the first checked Homebrew example. Only --install changes Homebrew."""
import argparse
import json
import os
from pathlib import Path
import platform
import re
import subprocess
import sys
import tempfile
import time

FORMULA = "parasxos/tap/rattle-arm64"


def read(*cmd):
    return subprocess.check_output(cmd, text=True, timeout=10, stderr=subprocess.DEVNULL).strip()


def hardware():
    def sysctl(name):
        return read('/usr/sbin/sysctl', '-n', name)

    chip = sysctl('machdep.cpu.brand_string')
    model = sysctl('hw.model')
    try:
        hypervisor = sysctl('kern.hv_vmm_present')
    except (OSError, subprocess.SubprocessError):
        hypervisor = None
    if hypervisor == '1' or model.startswith('VirtualMac'):
        machine = 'virtual'
    elif hypervisor == '0' and model.startswith(('Mac', 'iMac')):
        machine = 'physical'
    else:
        machine = 'unknown'
    return dict(chip=chip, base_model=bool(re.fullmatch(r'Apple M[1-9][0-9]*', chip)),
                machine=machine, github_actions=os.environ.get("GITHUB_ACTIONS") == "true",
                arch=platform.machine(), page_bytes=int(sysctl('hw.pagesize')),
                memory_bytes=int(sysctl('hw.memsize')), macos=platform.mac_ver()[0],
                load_1m=round(os.getloadavg()[0], 2))


def received():
    """All traffic received on the default interface, including other programs."""
    try:
        route = read('/sbin/route', '-n', 'get', 'default')
        name = next(line.split()[-1] for line in route.splitlines()
                    if line.strip().startswith('interface:'))
        lines = read('/usr/sbin/netstat', '-ibn', '-I', name).splitlines()
        column = lines[0].split().index('Ibytes')
        row, = [line.split() for line in lines[1:] if '<Link#' in line]
        if len(row) != len(lines[0].split()):
            return None
        return name, int(row[column])
    except (OSError, ValueError, IndexError, StopIteration, subprocess.SubprocessError):
        return None


def incoming(before, after):
    if before and after and before[0] == after[0] and after[1] >= before[1]:
        return after[1] - before[1]
    return None


def scenarios(prefix, work, env):
    """Use the installed library builder and perform one local AppKit action."""
    fixture = Path(__file__).resolve().parents[3] / "community/mac-comparison/fixtures/library.crates"
    if not fixture.is_file():
        raise ValueError("the scenarios require community/mac-comparison/fixtures")
    clean = {k: v for k, v in env.items() if not k.startswith(("RATTLE_", "PYTHON"))}
    clean["HOME"] = str(work)
    library = subprocess.run([prefix / "bin/rattle-mac", fixture, "--prove", "--library"],
                             cwd=work, env=clean, capture_output=True, text=True, timeout=600)
    expected = "Checked multiply and the crates below it. No program or verdict."
    if library.returncode or expected not in library.stderr.splitlines():
        sys.stderr.write(library.stderr)
        raise ValueError("expected the multiply library check")
    live = prefix / "bin/rattle-live"
    subprocess.run([live, "new", "counter"], cwd=work, env=clean, stdin=subprocess.DEVNULL,
                   check=True, stdout=sys.stderr, timeout=60)
    click = subprocess.run([live, "--check-click", "win"], cwd=work / "counter",
                           env=clean, stdin=subprocess.DEVNULL, capture_output=True,
                           check=True, text=True, timeout=360)
    events = [json.loads(row)["event"] for row in click.stderr.splitlines() if row.startswith("{")]
    result = json.loads(click.stdout)
    if events != ["building", "activated", "stopped"] or result.get("state") != 10:
        raise ValueError("expected one live activation and a click worth 10")
    return dict(library="multiply checked", live_state=result["state"],
                live_events=events)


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


def measure(install, work, extra=False):
    env = os.environ.copy()
    result = dict(**hardware(), fetch_seconds=None, install_seconds=None,
                  install_to_result_seconds=None, cache_download_bytes=None,
                  network_bytes=None, interface_received_bytes=None)
    if install:
        installed_names = subprocess.check_output(["brew", "list", "--formula"], text=True).splitlines()
        if any(name.rsplit("/", 1)[-1] == "rattle-arm64" for name in installed_names):
            raise ValueError("Rattle is already installed. Omit --install to time only the build.")
        before = received()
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
        result.update(interface_received_bytes=incoming(before, received()),
                      install_to_result_seconds=round(total, 3), under_5_minutes=total < 300,
                      cache_download_bytes=size(cache / "downloads"))
    result.update(version=prefix.name, source=(prefix / "libexec/SOURCE").read_text().strip(),
                  installed_bytes=size(prefix), checked=True, proof_reuse=reuse,
                  first_result_seconds=round(elapsed, 3), under_30_seconds=elapsed < 30)
    if extra:
        result.update(scenarios(prefix, work, env))
    return result


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("--install", action="store_true",
                     help="fetch and install the public formula on a Mac without Rattle, leave it installed")
    cli.add_argument("--scenarios", action="store_true",
                     help="after timing, test the library and click the AppKit counter")
    args = cli.parse_args()
    if sys.platform != "darwin" or platform.machine() != "arm64":
        cli.error("run natively on Apple Silicon")
    try:
        with tempfile.TemporaryDirectory() as tmp:
            print(json.dumps(measure(args.install, Path(tmp).resolve(), args.scenarios), indent=2))
    except (OSError, ValueError, subprocess.SubprocessError) as error:
        cli.exit(1, f"first result: {error}\n")
