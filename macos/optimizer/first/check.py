#!/usr/bin/env python3
# SPDX-License-Identifier: Apache-2.0
"""Compare separate and paired checked baseline outputs on the constant example."""
import argparse
from hashlib import sha256
import json
import os
from pathlib import Path
import platform
import re
import resource
import subprocess
import sys
import tempfile
import time

HERE = Path(__file__).resolve().parent
MAC = HERE.parents[1]
sys.path.insert(0, str(MAC / "bench/host-opt"))
from verdict import digest, release, run

SOURCE = MAC / "proofs/constant/main.rt"
ARGS = ["--crate-name", "app", "--threads", "2", "--output"]


def require(condition, message):
    if not condition:
        raise ValueError(message)


def options(kit):
    flags = ["--logic-hashes", "kit/logic/hashes"]
    for line in (kit / "share/rattle/logic/hashes").read_text().splitlines():
        name = line.split()[0]
        flags.extend(["--logic", f"{name}=kit/logic/{name}"])
    return flags


def prepare(kit, compiler, work):
    """Use only the proof layers that this particular signed executable produced."""
    work.mkdir()
    share = kit / "share/rattle"
    (work / "kit").symlink_to(share, target_is_directory=True)
    (work / "main.rt").write_bytes(SOURCE.read_bytes())
    original = compiler == release(kit)
    flags = options(kit)
    logic = [compiler, "logic", *ARGS, "checked", "--library-crates", "core", *flags]
    if original:
        # The installed logic was packed with five threads. Restore only that exact recipe.
        # No logic command runs here. All commands we run use two threads.
        sys.path.insert(0, str(share / "host"))
        from proof_cache import Cache
        logic[logic.index("--threads") + 1] = "5"
        Cache(work / "cache", compiler, share, work, reuse_only=True).logic(
            logic, work / "checked", None)
    else:
        run(work, logic)
    print(work.name, "logic ready", file=sys.stderr, flush=True)
    flags += ["--checked-logic", "checked", "--antt", "Lib.antt=kit/host/Lib.antt"]
    run(work, [compiler, "theorem", *ARGS, "app.theorem", "main.rt", *flags])
    bad = SOURCE.read_text().replace("    42\n", "    43\n")
    (work / "bad.rt").write_text(bad)
    failed = subprocess.run([compiler, "theorem", *ARGS, "bad.theorem", "bad.rt", *flags],
                            cwd=work, capture_output=True, stdin=subprocess.DEVNULL, timeout=180)
    require(failed.returncode == 1 and not (work / "bad.theorem").exists()
            and b"goal returns" in failed.stderr and b"result = 43" in failed.stderr,
            f"expected a failed return clause: {failed.stderr[-512:]}")
    (work / "refusal").write_bytes(failed.stderr)


def theorem(work, compiler):
    data = (work / "app.theorem").read_bytes()
    kernels = re.findall(rb"--@ kernel ([^\n]+)\n", data)
    fields = re.findall(rb"--@ (?:module|source|content|exports) [^\n]+\n", data)
    host = digest(compiler)
    require(kernels and len(fields) == 4 * len(kernels)
            and all(line.endswith(b".bid-" + host.encode()) for line in kernels),
            f"{work.name} has unexpected theorem headers")
    return dict(host=host, sha256=sha256(data).hexdigest(), modules=len(kernels),
                headers=sha256(b"".join(fields)).hexdigest())


def cpu():
    usage = resource.getrusage(resource.RUSAGE_CHILDREN)
    return usage.ru_utime + usage.ru_stime


def checked(kit, work, compiler, paired):
    flags = [*options(kit), "--checked-logic", "checked"]
    outputs = [("paired.elf", "--baseline")] if paired else [("app.mir", "--mir"), ("app.elf", "--baseline")]
    times = {}
    for output, flag in outputs:
        require(not (work / output).exists() and not (work / (output + ".cache")).exists(),
                "verdict needs a fresh output and cache")
        command = [compiler, "verdict", *ARGS, output, *flags, flag, "app.theorem"]
        before = cpu()
        start = time.monotonic()
        run(work, command)
        elapsed = time.monotonic() - start
        times[output] = dict(seconds=round(elapsed, 4), cpu_seconds=round(cpu() - before, 4))
        print(work.name, output, times[output], file=sys.stderr, flush=True)
    name = "paired" if paired else "app"
    image = work / (name + ".elf")
    run(work, [kit / "bin/rattle-native", "--image", image, "-o", work / name, "--checked"])
    run(work, ["/usr/bin/codesign", "--verify", "--strict", work / name])
    result = subprocess.run([work / name], cwd=work, stdin=subprocess.DEVNULL,
                            capture_output=True, timeout=30)
    require(result.returncode == 42 and not result.stdout and not result.stderr,
            f"unexpected signed Mac program result: {result}")
    return times


def compare(kit, compiler, stock, pair):
    original = release(kit)
    summaries = dict(release=theorem(stock, original), experiment=theorem(pair, compiler))
    require(summaries["release"]["headers"] == summaries["experiment"]["headers"]
            and summaries["release"]["host"] != summaries["experiment"]["host"]
            and summaries["release"]["sha256"] != summaries["experiment"]["sha256"],
            "expected matching theorem module headers and separate compiler identities")
    load = round(os.getloadavg()[0], 2)
    timing = dict(release=checked(kit, stock, original, False),
                  separate=checked(kit, pair, compiler, False),
                  paired=checked(kit, pair, compiler, True))
    hashes = {}
    for ext in (".mir", ".elf", ".mir.axioms", ".elf.axioms", ""):
        paths = (stock / ("app" + ext), pair / ("app" + ext), pair / ("paired" + ext))
        if ext.endswith(".axioms") and all(not path.exists() for path in paths):
            continue
        data = paths[0].read_bytes()
        require(data and all(path.read_bytes() == data for path in paths[1:]), f"changed {ext}")
        hashes[ext or "macho"] = sha256(data).hexdigest()
    for name in ("main.rt", "bad.rt", "refusal"):
        require((stock / name).read_bytes() == (pair / name).read_bytes(), f"changed {name}")
        hashes[name] = digest(stock / name)
    require(hashes["main.rt"] == digest(SOURCE), "source changed")
    for folder, key in ((stock, "release"), (pair, "experiment")):
        require(digest(folder / "app.theorem") == summaries[key]["sha256"], "theorem changed")
    # Keep the refused verdict and any partial cache it writes outside the measured builds.
    control = pair / "foreign"
    control.mkdir()
    for name in ("kit", "checked"):
        (control / name).symlink_to(pair / name, target_is_directory=True)
    (control / "main.rt").write_bytes(SOURCE.read_bytes())
    flags = [*options(kit), "--checked-logic", "checked"]
    refused = subprocess.run([compiler, "verdict", *ARGS, "paired.elf", *flags, "--baseline",
                              stock / "app.theorem"], cwd=control, stdin=subprocess.DEVNULL,
                             capture_output=True, timeout=180)
    require(refused.returncode == 1 and b"another build of antt" in refused.stderr
            and not any((control / name).exists() for name in ("paired.mir", "paired.elf")),
            f"expected rejection of release theorem: {refused.stderr[-512:]}")
    return dict(macos=platform.mac_ver()[0], cpu=subprocess.check_output(
        ["/usr/sbin/sysctl", "-n", "machdep.cpu.brand_string"], text=True).strip(),
        threads=2, load_1m=load, verdicts=timing, theorems=summaries, matches=hashes,
        signed_exit=42, false_contract_exit=1, foreign_theorem_exit=refused.returncode)


def check(kit, generation, bridge, bridge_sha):
    release(kit)
    os.environ.update(MACOSX_DEPLOYMENT_TARGET="26.0", RATTLE_MACOS_MIN="26.0")
    with tempfile.TemporaryDirectory() as tmp:
        root = Path(tmp).resolve()
        build, stock, pair = root / "build", root / "stock", root / "pair"
        build.mkdir()
        subprocess.run([sys.executable, "-IB", HERE / "instrument.py", kit, generation,
                        bridge, build, bridge_sha], check=True, stdin=subprocess.DEVNULL,
                       stdout=sys.stderr)
        compiler = build / "rattle"
        prepare(kit, compiler, pair)
        prepare(kit, release(kit), stock)
        result = compare(kit, compiler, stock, pair)
        result.update(generation=digest(generation / "generation.json"), bridge=bridge_sha,
                      patch=digest(HERE / "pair.patch"))
        return result


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("kit", type=Path)
    cli.add_argument("generation", type=Path)
    cli.add_argument("bridge", type=Path)
    cli.add_argument("--bridge-sha256", required=True, help="trusted hash of the Darwin AnTT archive")
    args = cli.parse_args()
    print(json.dumps(check(args.kit.resolve(strict=True), args.generation.resolve(strict=True),
                           args.bridge.resolve(strict=True), args.bridge_sha256), indent=2))
