#!/usr/bin/env python3
# SPDX-License-Identifier: Apache-2.0
"""Measure two hosts in alternating pairs. Require identical positive and negative verdicts first."""
import argparse
from hashlib import sha256
import importlib.util
import json
import os
from pathlib import Path
import platform
import re
import resource
from statistics import median
import subprocess
import sys
import time
import zlib

from bridge import RECEIPT
from verdict import MAC, digest, release, source

sys.path.insert(0, str(MAC.parent / "arm64-evidence/wc/relax"))
import holds

PAIRS = {"chain": 4, "compress": 2}


def check(work, hosts):
    records = []
    for name, tool in hosts.items():
        folder = work / name
        evidence = json.loads((folder / "checked.json").read_bytes())
        if evidence.pop("host") != digest(tool) or evidence["exit"] != 42 or evidence["rejected_exit"] != 1:
            raise ValueError(f"{name} has no matching verdicts")
        for filename in ("app", "main.rt", "app.mir", "app.elf", "bad.rt"):
            if evidence[filename] != digest(folder / filename):
                raise ValueError(f"changed {name} {filename}")
        if (folder / "main.rt").read_text() != source():
            raise ValueError("checked workload changed")
        records.append(evidence)
    if records[0] != records[1]:
        raise ValueError("the hosts disagreed on a verdict or its output")
    return records[0]


def project(root, args):
    # Fingerprint source trees, including files that the selected entry points may skip.
    paths = [Path(arg.split("=", 1)[1].split(",", 1)[0]) for arg in args if "=" in arg]
    files = [root / path for path in paths if path.name == "main.rt" and path.parent == Path(".")]
    for path in paths:
        if path.parent != Path("."):
            files.extend((root / path.parent).rglob("*.rt"))
    lines = 0
    hashes = {}
    for path in sorted(files):
        data = path.read_bytes()
        hashes[str(path.relative_to(root))] = sha256(data).hexdigest()
        lines += len(data.splitlines())
    return {"files": len(hashes), "lines": lines, "crates": len(paths),
            "sha256": sha256(json.dumps(hashes, sort_keys=True).encode()).hexdigest()}


def compressor(frozen):
    src = frozen / "src"
    spec = importlib.util.spec_from_file_location("compress", src / "macos/compression/build.py")
    build = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(build)
    # The release example's crate graph. Request an ELF for comparison before Mac linking.
    command = build.command(None, "compress", "baseline", "app.elf")
    if command[3:5] != ["--target", "aarch64-macos"]:
        raise ValueError("unexpected build recipe")
    return [word.replace(str(src / "rattle"), "rattle") for word in command[1:3] + command[5:]]


def cpu():
    usage = resource.getrusage(resource.RUSAGE_CHILDREN)
    return usage.ru_utime + usage.ru_stime


def guest(data):
    loads, size, _, _ = holds.image_of(data)
    start = loads[1]["offset"]
    return {"text_bytes": size, "text_sha256": sha256(data[start:start+size]).hexdigest(),
            "elf_bytes": len(data), "elf_sha256": sha256(data).hexdigest()}


def build(tool, folder, args):
    output = folder / "app.elf"
    output.unlink(missing_ok=True)
    before = cpu()
    start = time.perf_counter_ns()
    run = subprocess.run([tool, *args, "--threads", "2"], cwd=folder, capture_output=True,
                         stdin=subprocess.DEVNULL, timeout=300, check=True)
    elapsed = time.perf_counter_ns() - start
    processor = cpu() - before
    if run.stdout or run.stderr != b"note: this build checks no proof, so no theorem covers it\n":
        raise ValueError(f"unexpected compiler messages: {run}")
    return elapsed, round(processor * 1e9), guest(output.read_bytes())


def execute(kit, folder, name):
    app = folder / "app"
    subprocess.run([kit / "bin/rattle-native", "--image", folder / "app.elf", "-o", app],
                   check=True, timeout=60)
    if name == "chain":
        run = subprocess.run([app], capture_output=True, input=b"", timeout=15)
        if run.returncode != 42 or run.stdout or run.stderr:
            raise ValueError(f"unexpected chain result: {run}")
    else:
        data = bytes(range(256)) * 32
        run = subprocess.run([app, "1"], input=data, capture_output=True, timeout=15, check=True)
        if zlib.decompress(run.stdout) != data or run.stderr:
            raise ValueError("zlib round trip failed")
    return {"exit": run.returncode, "stdout_sha256": sha256(run.stdout).hexdigest(),
            "executable_sha256": digest(app)}


def measure(kit, folder, name, hosts, args):
    inputs = project(folder, args)
    samples = []
    image = None
    # Pair zero is a warmup. Balance the order of the other pairs.
    for index in range(PAIRS[name] + 1):
        for who in list(hosts)[::1 if index % 2 == 0 else -1]:
            elapsed, processor, current = build(hosts[who], folder, args)
            if image is not None and current != image:
                raise ValueError("guest code or image changed")
            image = current
            samples.append({"host": who, "pair": index, "elapsed_ns": elapsed, "cpu_ns": processor})
            print(name, index, who, elapsed, processor, file=sys.stderr, flush=True)
    if inputs != project(folder, args):
        raise ValueError(f"{name} source changed")
    return {"inputs": inputs, "guest": image, "ran": execute(kit, folder, name), "samples": samples,
            "summary": summarize(samples)}


def summarize(samples):
    summary = {}
    for who in ("release", "tuned"):
        measured = [s for s in samples if s["pair"] and s["host"] == who]
        mid = median(s["elapsed_ns"] for s in measured)
        summary[who] = {"median_ns": mid, "mad_ns": median(abs(s["elapsed_ns"] - mid) for s in measured),
                        "median_cpu_ns": median(s["cpu_ns"] for s in measured)}
    return summary


def details(work, hosts):
    # Theorem serialization contains host-specific seals. Compare the module headers independently.
    tools = {k: digest(v) for k, v in hosts.items()}
    theorems = {}
    for name in hosts:
        data = (work / name / "app.theorem").read_bytes()
        kernels = re.findall(rb"--@ kernel ([^\n]+)\n", data)
        fields = re.findall(rb"--@ (?:module|source|content|exports) [^\n]+\n", data)
        if not kernels or len(fields) != 4 * len(kernels) or any(
                not line.endswith(b".bid-" + tools[name].encode()) for line in kernels):
            raise ValueError(f"{name} theorem has unexpected build stamps or headers")
        theorems[name] = {"sha256": sha256(data).hexdigest(), "modules": len(kernels),
                          "headers_sha256": sha256(b"".join(fields)).hexdigest()}
    if theorems["release"]["headers_sha256"] != theorems["tuned"]["headers_sha256"]:
        raise ValueError("theorem module headers disagree")
    return {"hosts": tools, "verdicts": check(work, hosts), "theorems": theorems,
            "cpu": subprocess.check_output(["sysctl", "-n", "machdep.cpu.brand_string"], text=True).strip(),
            "macos": platform.mac_ver()[0], "threads": 2, "link_sha256": digest(work / "link.json")}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("frozen", type=Path)
    parser.add_argument("kit", type=Path)
    parser.add_argument("work", type=Path)
    args = parser.parse_args()
    frozen, kit, work = (p.resolve(strict=True) for p in (args.frozen, args.kit, args.work))
    hosts = {"release": release(kit), "tuned": work / "candidate/rattle"}
    link = json.loads((work / "link.json").read_bytes())
    if (link["host"] != digest(hosts["tuned"]) or link["generation"] != RECEIPT
            or digest(frozen / "gen2/generation.json") != RECEIPT):
        raise ValueError("unexpected generation or candidate")
    result = details(work, hosts)
    result["load_before"] = os.getloadavg()
    for name, words in (("chain", ["build", "--unproved", "--baseline", "--crate-name", "app",
                                   "--output", "app.elf", "app=main.rt"]),
                        ("compress", compressor(frozen))):
        folder = work / name
        folder.mkdir()
        (folder / "rattle").symlink_to(frozen / "src/rattle", target_is_directory=True)
        (folder / "main.rt").write_text(source())
        result[name] = measure(kit, folder, name, hosts, words)
        (folder / "samples.json").write_text(json.dumps(result[name], indent=2) + "\n")
    result["load_after"] = os.getloadavg()
    if any(result[key] != value for key, value in details(work, hosts).items()):
        raise ValueError("inputs changed")
    print(json.dumps(result, indent=2, sort_keys=True))


if __name__ == "__main__":
    main()
