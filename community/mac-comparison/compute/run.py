#!/usr/bin/env python3
# SPDX-License-Identifier: Apache-2.0
"""Compare the five compute cases on the pinned Apple Silicon kits."""
import argparse
from datetime import date
import hashlib
import json
import os
from pathlib import Path
from statistics import median
import subprocess
import sys

HERE = Path(__file__).resolve().parent
BENCH = HERE.parents[2] / "macos/bench"
sys.path.insert(0, str(HERE.parent))
from freeze import digest, verify
from measure import metadata

CASES = dict(lookup=400_000, sieve=3_000_000, matrix=256, spectral=384, nbody=640)
SEEDS = (1, 2027, 42) * 3
MANIFEST = "app work.rs std\n"
OURS = {"base": ["--unproved"], "quick": ["--unproved", "--quick"]}
PEERS = {"mpe": [], "peerquick": ["--quick"], "native": ["--native-o3"],
         "whole": ["--native-o3", "--whole-program"], "llvm": ["--unproved-o3"]}
RUST = ["--edition", "2024", "-O", "-C", "overflow-checks=on"]
MISSING = {"llvm": "variant-b-llvm/build.sh: No such file or directory",
           "peerquick": "--quick needs a matching Quick compiler and BUILDINFO (install.sh --quick)"}
HOSTED = {"o3": (), "program": ("--whole-program", "--threads", "2")}
FOCUS = ("o3", "native", "whole")


def source(cached=False):
    """Use the original kernels without compiling the unrelated benchmarks."""
    work = (BENCH / "workloads/work.rs").read_text()
    inputs = (BENCH / "inputs/inputs.rs").read_text()

    def part(text, start, end):
        offset = text.index(start)
        return text[offset:text.index(end, offset)]

    spectral = (HERE / ("cached.rs" if cached else "direct.rs")).read_text()
    kernels = (HERE / "kernels.rs").read_text().replace("// SPECTRAL", spectral)
    return "".join((kernels, "\n",
                    part(work, "fn next(", "fn loops("),
                    part(work, "fn sort_values(", "fn sort("),
                    part(work, "fn lookup(", "fn parse("),
                    part(work, "fn sieve(", "fn atomics("),
                    part(inputs, "fn unit(", "fn keys("),
                    part(inputs, "fn units(", "/// Memory")))


def sha(text):
    return hashlib.sha256(text.encode()).hexdigest()


def build(folder, ours, mpe, cached=False):
    sys.path.insert(0, str(BENCH.parent / "observe"))
    import hosted
    folder.mkdir()
    manifest = folder / "work.crates"
    manifest.write_text(MANIFEST)
    (folder / "work.rs").write_text(source(cached))
    subprocess.run(["rustc", *RUST, "work.rs", "-o", "reference"], cwd=folder, check=True)
    kit = ours.resolve().parents[1] / "libexec"
    for name, flags in HOSTED.items():
        if cached and name not in FOCUS:
            continue
        if cached:
            flags = ("--threads", "2")
        asm = folder / f"{name}.s"
        notes = hosted.build(kit, manifest, asm, "O3", "macos", notes=True, inside=True, extra=flags)
        (folder / f"{name}.log").write_text(notes)
        hosted.link(asm, folder / name)
    for driver, modes in ((ours, OURS), (mpe, PEERS)):
        home = folder / (next(iter(modes)) + "-home")
        home.mkdir()
        for name, flags in modes.items():
            if cached and name not in FOCUS:
                continue
            command = [driver, manifest.name, *flags, "-o", name]
            done = subprocess.run(command, cwd=folder, capture_output=True, timeout=600,
                                  env=dict(os.environ, HOME=str(home), LC_ALL="C"))
            log = (done.stdout + done.stderr).decode(errors="replace")
            (folder / f"{name}.log").write_text(log)
            if done.returncode and not (name in MISSING and MISSING[name] in log):
                raise ValueError(f"{name} failed: {log[-500:]}")
            if digest(folder / "work.rs") != sha(source(cached)) or digest(manifest) != sha(MANIFEST):
                raise ValueError(f"{name} changed its input")


def once(program, seed):
    command = [program, str(seed), *map(str, CASES.values())]
    done = subprocess.run(command, capture_output=True, timeout=60, check=True)
    lines = done.stdout.splitlines()
    if done.stderr or len(lines) != len(CASES):
        raise ValueError(f"unexpected output from {program.name}: {done}")
    values, times = [], []
    for line in lines:
        result, ns = map(int, line.split())
        if line != f"{result} {ns}".encode() or ns <= 0:
            raise ValueError(f"bad sample from {program.name}: {line}")
        values.append(str(result))
        times.append(ns)
    return dict(result=values, ns=times)


def program_names(cached):
    if cached:
        return [*FOCUS, *(f"before_{name}" for name in FOCUS)]
    return [*OURS, *HOSTED, *PEERS]


def summary(report, before=None):
    """Check all paired answers before ranking. Exclude round zero only."""
    pins = verify(HERE.parent)
    cached = before is not None
    if (report["source"] != sha(source(cached)) or report["manifest"] != sha(MANIFEST)
            or report["cases"] != CASES or list(report["cases"]) != list(CASES)
            or any(report["machine"]["versions"][key] != pins[key] for key in ("ours", "mpe"))):
        raise ValueError("unexpected inputs")
    modes = program_names(cached)
    if cached:
        if report["reference"] != before["reference"]:
            raise ValueError("answer changed after optimization")
        for m in FOCUS:
            if report["programs"][f"before_{m}"] != before["programs"][m]:
                raise ValueError("control program changed")
    for name, reason in report["unavailable"].items():
        if name not in MISSING or reason != MISSING[name]:
            raise ValueError("unexpected missing mode")
        modes.remove(name)
    runs = report["rounds"]
    if len(runs) != 1 + len(SEEDS) or set(report["programs"]) != {*modes, "reference"}:
        raise ValueError("incomplete trial")
    for i, (row, seed) in enumerate(zip(runs, (7, *SEEDS))):
        order = modes[i % len(modes):] + modes[:i % len(modes)]
        if row["seed"] != seed or list(row["runs"]) != order:
            raise ValueError(f"unmatched round {i}")
        for sample in row["runs"].values():
            if (sample["result"] != report["reference"][str(seed)] or
                    len(sample["result"]) != len(CASES) or len(sample["ns"]) != len(CASES)
                    or any(type(t) != int or t <= 0 for t in sample["ns"])):
                raise ValueError(f"wrong result or time in round {i}")
    results = {}
    for j, case in enumerate(CASES):
        samples = {m: [r["runs"][m]["ns"][j] for r in runs[1:]] for m in modes}
        times = {m: median(series) for m, series in samples.items()}
        peer = min((m for m in modes if m in PEERS), key=times.get)
        losses = {m: sum(a * 100 > b * 105 for a, b in zip(samples[m], samples[peer]))
                  for m in (*OURS, *HOSTED) if m in modes}
        results[case] = dict(median_ns=times, peer=peer, losses=losses,
                             within_5_percent=times["o3"] * 100 <= times[peer] * 105)
    return results


def save(dest, report):
    # Keep one sample on a line without burying the medians in thousands of lines.
    rows = []
    for row in report["rounds"]:
        samples = ",\n".join(f'      "{key}": {json.dumps(value)}' for key, value in row["runs"].items())
        rows.append('    {"seed": %d, "load_1m": %s, "runs": {\n%s\n    }}' %
                    (row["seed"], row["load_1m"], samples))
    body = json.dumps(dict(report, rounds=[]), indent=2)
    dest.write_text(body.replace('"rounds": []', '"rounds": [\n' + ",\n".join(rows) + "\n  ]") + "\n")


def measure(folder, machine, previous=None):
    cached = previous is not None
    before = json.loads((previous / "trial.json").read_text()) if cached else None
    if cached and summary(before) != before["summary"]:
        raise ValueError("invalid original trial")
    if digest(folder / "work.rs") != sha(source(cached)) or digest(folder / "work.crates") != sha(MANIFEST):
        raise ValueError("wrong source")
    modes = program_names(cached)
    unavailable = {}
    for name, reason in MISSING.items():
        if name in modes and reason in (folder / f"{name}.log").read_text() and not (folder / name).exists():
            modes.remove(name)
            unavailable[name] = reason
    binaries = {m: (previous / m[7:] if m.startswith("before_") else folder / m)
                for m in [*modes, "reference"]}
    programs = {m: digest(p) for m, p in binaries.items()}
    oracle = {str(s): once(folder / "reference", s)["result"] for s in dict.fromkeys((7, *SEEDS))}
    report = dict(date=date.today().isoformat(), machine=machine, cases=CASES, source=sha(source(cached)),
                  manifest=sha(MANIFEST), programs=programs, unavailable=unavailable,
                  reference=oracle, rounds=[])
    dest = folder / "trial.json"
    if dest.exists():
        raise ValueError("choose a new destination")
    for i, seed in enumerate((7, *SEEDS)):
        row = dict(seed=seed, load_1m=os.getloadavg()[0], runs={})
        for m in modes[i % len(modes):] + modes[:i % len(modes)]:
            row["runs"][m] = once(binaries[m], seed)
            if row["runs"][m]["result"] != oracle[str(seed)]:
                raise ValueError(f"{m} failed to match rustc for seed {seed}")
        report["rounds"].append(row)
        print(i, seed, row["load_1m"], flush=True)
        save(dest, report)
    report["summary"] = summary(report, before)
    save(dest, report)
    return report["summary"]


def details(ours, mpe):
    machine = metadata(ours, mpe)
    if machine["arch"] != "arm64" or sys.platform != "darwin":
        raise ValueError("use a native Apple Silicon terminal")
    del machine["inputs"]
    machine["rustc"] = subprocess.check_output(["rustc", "-V"], text=True).strip()
    return machine


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("--ours", type=Path, required=True)
    cli.add_argument("--mpe", type=Path, required=True)
    cli.add_argument("directory", type=Path)
    args = cli.parse_args()
    folder = args.directory.resolve()
    machine = details(args.ours, args.mpe)
    build(folder, args.ours, args.mpe)
    print(json.dumps(measure(folder, machine), indent=2))
    fixed = folder / "cached"
    build(fixed, args.ours, args.mpe, cached=True)
    print(json.dumps(measure(fixed, machine, folder), indent=2))
