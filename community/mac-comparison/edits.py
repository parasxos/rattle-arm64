#!/usr/bin/env python3
# SPDX-License-Identifier: Apache-2.0
"""Time twenty warm dependency changes using the two explicit, pinned drivers."""
import argparse
from datetime import date
import hashlib
import json
import os
from pathlib import Path
import platform
import shutil
import statistics
import subprocess
import sys
import tempfile

from freeze import CASES, HERE, digest
from measure import PORTS, metadata, timed
from compare import proof

COUNT = 20


def project(root, port, driver):
    folder = root / port
    folder.mkdir()
    for name in CASES["project"][0]:
        shutil.copyfile(HERE / "fixtures" / name, folder / name)
    home = folder / "home"
    home.mkdir()
    temp = folder / "tmp"
    temp.mkdir()
    env = {"HOME": str(home), "PATH": f"{driver.parent}:/opt/homebrew/bin:/usr/bin:/bin:/usr/sbin:/sbin",
           "TMPDIR": str(temp), "LC_ALL": "C", "LANG": "C"}
    return folder, env


def run_edit(index, directory, port, driver, folder, env):
    factor = index + 2
    source = (HERE / "fixtures/multiply.rt").read_bytes()
    if source.count(b" * 2\n") != 1:
        raise ValueError("unexpected dependency")
    changed = source.replace(b" * 2\n", f" * {factor}\n".encode())
    (folder / "multiply.rt").write_bytes(changed)
    exe = folder / "app"
    exe.unlink(missing_ok=True)
    log = directory / f"{index:02}-{port}.log"
    args = ["app.crates", *(["--unproved"] if port == "ours" else []), "-o", "app"]
    build, _, log_text = timed([driver, *args], folder, env, log, 120)
    row = dict(port=port, edit=index, factor=factor, command=args,
               dependency=hashlib.sha256(changed).hexdigest(), build=build, outcome="build failed")
    if build["exit"] or not exe.is_file():
        return row
    if not ("--unproved" in log_text if port == "ours" else
            proof(port, False, 0, log_text) == "none (documented default)"):
        return dict(row, outcome="unchecked route unconfirmed")
    result, output, error = timed([exe], folder, env, log.with_suffix(".run"), 15)
    passed = result["exit"] == 0 and output == f"{5 * factor}\n".encode() and not error
    return dict(row, run=result, outcome="matched" if passed else "unexpected program result",
                seconds=round(build["seconds"] + result["seconds"], 4))


def summary(rows):
    if len(rows) != (COUNT + 1) * 2 or any(r["outcome"] != "matched" for r in rows):
        raise ValueError("incomplete trial")
    source = (HERE / "fixtures/multiply.rt").read_bytes()
    for i in range(COUNT + 1):
        changed = source.replace(b" * 2\n", f" * {i + 2}\n".encode())
        a, b = rows[2*i:2*i+2]
        order = PORTS[::-1] if i % 2 else PORTS
        if not (a["edit"] == b["edit"] == i and a["dependency"] == b["dependency"] == hashlib.sha256(changed).hexdigest()
                and (a["port"], b["port"]) == order and
                a["run"]["stdout_sha256"] == b["run"]["stdout_sha256"] ==
                hashlib.sha256(f"{5 * (i + 2)}\n".encode()).hexdigest()):
            raise ValueError(f"unmatched pair {i}")
        for row in (a, b):
            if (row["factor"] != i + 2 or row["build"]["exit"] or row["run"]["exit"]
                    or row["seconds"] != round(row["build"]["seconds"] + row["run"]["seconds"], 4)):
                raise ValueError(f"inconsistent measurement {i}")
    results = {}
    for port in PORTS:
        warm = [r for r in rows if r["port"] == port and r["edit"]]
        times = sorted(r["seconds"] for r in warm)
        results[port] = dict(median=statistics.median(times), p95=times[18],
                             build_median=statistics.median(r["build"]["seconds"] for r in warm),
                             run_median=statistics.median(r["run"]["seconds"] for r in warm))
    a, b = (results[p] for p in PORTS)
    results["target_met"] = a["median"] <= 0.8*b["median"] and a["p95"] <= b["p95"]
    return results


def measure(ours, mpe, directory):
    report = dict(date=date.today().isoformat(), machine=metadata(ours, mpe), runs=[])
    if platform.machine() != "arm64" or sys.platform != "darwin":
        raise ValueError("use a native Apple Silicon terminal")
    directory.mkdir()
    dest = directory / "edits.json"
    drivers = dict(ours=ours, mpe=mpe)
    with tempfile.TemporaryDirectory() as tmp:
        roots = {k: project(Path(tmp).resolve(), k, v) for k, v in drivers.items()}
        for i in range(COUNT + 1):
            for port in PORTS[::-1] if i % 2 else PORTS:
                row = run_edit(i, directory, port, drivers[port], *roots[port])
                report["runs"].append(row)
                dest.write_text(json.dumps(report, indent=2) + "\n")
                print(i, port, row["outcome"], row.get("seconds"), flush=True)
                if row["outcome"] != "matched":
                    raise ValueError("stopped at the first mismatch")
                folder, _ = roots[port]
                for name in CASES["project"][0]:
                    wanted = row["dependency"] if name == "multiply.rt" else report["machine"]["inputs"][name]
                    if digest(folder / name) != wanted:
                        raise ValueError(f"changed input: {name}")
    report["summary"] = summary(report["runs"])
    dest.write_text(json.dumps(report, indent=2) + "\n")
    print(report["summary"])


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("--ours", type=Path, required=True)
    cli.add_argument("--mpe", type=Path, required=True)
    cli.add_argument("directory", type=Path)
    args = cli.parse_args()
    try:
        measure(args.ours, args.mpe, args.directory)
    except (OSError, ValueError, subprocess.SubprocessError) as error:
        cli.exit(1, f"edits: {error}\n")
