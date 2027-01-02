#!/usr/bin/env python3
# SPDX-License-Identifier: Apache-2.0
"""Compare raw per-test recordings. Keep exit 50, signal death and the rustc control separate."""
import argparse
from base64 import b64decode
from collections import Counter
import json
from pathlib import Path
import re
import signal

from run import WIDE_ID, WIDE_NAME


def measurements_only(x, arm):
    """Compare every byte except the two durations and rate in this one benchmark."""
    if (x["name"], x["id"], x["kind"]) != (WIDE_NAME, WIDE_ID, "ordinary"):
        return False
    duration = rb"\d+(?:\.\d+)?(?:ns|\xc2\xb5s|ms|s)"
    layout = (rb"2000 connections served and kept open in " + duration + rb"\n"
              rb"threads named wide-\*: 6\n"
              rb"(threads of the process: \d+ before the server, \d+ with 2000 connections open\n)"
              rb"800 requests on new connections beside 2000 idle ones: " + duration +
              rb" \(\d+ per second\)\n"
              rb"(one thread for each connection: \d+ threads before, \d+ with 200 connections open\n)")
    a, b = (re.fullmatch(layout, row["stdout"]) for row in (x, arm))
    return bool(a and b and a.groups() == b.groups())


def load(path):
    rows = json.loads(path.read_text())
    if (Counter(r["kind"] for r in rows) not in (
            {"ordinary": 150, "abort": 6, "unwind": 1},  # December recording
            {"ordinary": 144, "abort": 12, "unwind": 1})
            or len({r["name"] for r in rows}) != 157 or len({r["id"] for r in rows}) != 157):
        raise ValueError(f"{path} lacks the full inventory")
    for row in rows:
        for field in ("stdout", "stderr"):
            row[field] = b64decode(row[field], validate=True)
    return {r["name"]: r for r in rows}


def compare(left, right, *, benchmark=False):
    if left.keys() != right.keys():
        raise ValueError("the two test lists differ")
    counts = Counter()
    unexpected = []
    for name in sorted(left):
        x, arm = left[name], right[name]
        kind = x["kind"]
        engine = "rustc" if kind == "unwind" else "rattle"
        if (x["id"] != arm["id"] or kind != arm["kind"]
                or any(row["engine"] != engine for row in (x, arm))):
            raise ValueError(f"{name} has inconsistent metadata")
        differences = [k for k in ("status", "stdout", "stderr") if x[k] != arm[k]]
        expected = {"ordinary": 50, "abort": -signal.SIGILL, "unwind": 0}[kind]
        complete = all(not (r["timeout"] or r["missing"]) and r["status"] == expected for r in (x, arm))
        if not differences and all(r["status"] is not None for r in (x, arm)):
            counts[kind + "_equal"] += 1
        if complete:
            counts[kind] += 1
        # The Rust harness includes elapsed time. Report every raw difference
        # but use the selected test's result for that one reference only.
        timing = benchmark and differences == ["stdout"] and measurements_only(x, arm)
        if timing:
            print(f"{name}: only the benchmark durations or throughput differ")
        if not complete or (differences and kind != "unwind" and not timing):
            unexpected.append(name)
        if differences or not complete:
            print(f"{name} ({engine}) status {x['status']}/{arm['status']}, differences: {differences}")
            for field in ("stdout", "stderr"):
                if field in differences:
                    print(f"  {field} x86={x[field][:280]!r} arm={arm[field][:280]!r}")
    totals = Counter(row["kind"] for row in left.values())
    for kind, total in sorted(totals.items()):
        print(f"{kind}: {counts[kind]}/{total} expected results on both, "
              f"{counts[kind + '_equal']}/{total} identical status, stdout and stderr")
    return unexpected


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("x86", type=Path)
    cli.add_argument("arm", type=Path)
    cli.add_argument("--benchmark", action="store_true",
                     help="allow only durations and throughput to vary in the 2000 connection test")
    args = cli.parse_args()
    failed = compare(load(args.x86), load(args.arm), benchmark=args.benchmark)
    if failed:
        raise SystemExit(f"{len(failed)} comparison failures")
