#!/usr/bin/env python3
# SPDX-License-Identifier: Apache-2.0
"""Check the same AnTT core texts with both Linux kernels or the Mac kernel."""
import argparse
from dataclasses import dataclass
from hashlib import sha256
from pathlib import Path
import platform
import re
import subprocess
import sys
import tempfile

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from install import ROOT, native


@dataclass(frozen=True)
class Case:
    path: str
    show: str = ""
    allow: str = ""
    used: str = "none"
    missing: str = ""
    pin: str = ""


def fixture(name, *args, **kwargs):
    return Case("antt/fixtures/" + name + ".core.antt", *args, **kwargs)


AXIOMS = "accept/axioms/ADataDeclarationOverAnAxiom"
PRINT = "antt/crates/antt/tests/data/"
CASES = (
    fixture("accept/core/NamesThatNeedQuotesReadBack", "keep"),
    fixture("accept/theory/P3ThreeFieldsOfThreeNames", "row"),
    fixture("reject/theory/P3AQuotedNameIsTheNameItQuotes"),
    fixture("accept/core/DigitsWithALeadingZeroAreANameInQuotes", "the-number"),
    fixture("reject/core/AProjectionWithALeadingZeroAtTheNumber"),
    fixture("accept/core/ANumberTooLargeToReadTwin", "t"),
    fixture("reject/core/ANumberTooLargeToRead"),
    fixture(AXIOMS, "held", "T,t,n", "T, t"),
    fixture(AXIOMS, "stuck", "T,t,n", "n"),
    fixture(AXIOMS, allow="T,t", missing="n"),
    fixture(AXIOMS, missing="T, n, t"),
    fixture("reject/axioms/TwoAxiomsOfOneTypeAreNotEqual", allow="a,b"),
    Case(PRINT + "derived_plain.printed.txt", "s.R.y",
         pin="93b800e5c0800ea735c57d8f890ac3092da6ffd651ce582b962e9b719d0bcc37"),
    Case(PRINT + "derived_blocks.printed.txt", "s.D.rec_below",
         pin="5abe1b34dde3b035fcb1725e86db8a92277d7ab020cef8fa3a50a7918c2c5c29"),
)


def expected(case, data):
    if case.pin:
        if sha256(data).hexdigest() != case.pin:
            raise ValueError(f"{case.path} differs from the v0.3.2 print")
    else:
        header = data.decode().splitlines()[0]
        if "/reject/" in case.path:
            match = re.fullmatch(r"-- expect: reject \[(\w+)\](?: (\S+))?", header)
            if not match:
                raise ValueError(f"{case.path} lacks a pinned refusal")
            return " ".join(filter(None, match.groups()))
        if header != "-- expect: accept":
            raise ValueError(f"{case.path} lacks a pinned acceptance")
    if case.missing:
        return "missing " + case.missing
    return "accepted with axioms " + case.used


def run(checker, work, case, kernel):
    args = [checker, "--kernel", kernel, "-j", "1"]
    if case.allow:
        args += ["--allow-axioms", case.allow]
    if case.show:
        args += ["--show", case.show]
    return subprocess.run([*args, "input.core.antt"], cwd=work, capture_output=True,
                          text=True, timeout=30)


def verdict(result, kernel, show):
    lines = result.stdout.splitlines()
    if lines[:1] != ["kernel: " + kernel]:
        raise ValueError(f"missing kernel name for {kernel}")
    if result.returncode == 0 and not result.stderr and lines[-1] == "passed":
        name = f'"{show}"' if "." in show else show
        if (len(lines) >= 5 and re.fullmatch(r"checked: [1-9]\d* items?", lines[1])
                and re.match(re.escape(name) + r"(?: \{[^}]+\})? : .+", lines[-3])):
            used = re.fullmatch(r"-- it rests on .*; axioms: (.+)", lines[-2])
            if used:
                return "accepted with axioms " + used[1]
    if result.returncode == 1 and "passed" not in lines:
        reason = result.stderr.rstrip()
        missing = re.fullmatch(r"antt-core: these have no proof, and --allow-axioms .* "
                               r"does not name them: (.+)", reason)
        if missing:
            return "missing " + missing[1]
        fault = re.fullmatch(r'antt-core: "input\.core\.antt": (?:(\S+): )?'
                             r'\d+:\d+: (\w+): .+', reason)
        if fault:
            return " ".join(filter(None, (fault[2], fault[1])))
    raise ValueError(f"{kernel} exit {result.returncode}\n{result.stdout[-300:]}{result.stderr}")


def check(checker, root, kernels):
    if platform.system() == "Darwin":
        native(checker)
    version = platform.mac_ver()[0] or platform.release()
    print(platform.system(), version, platform.machine())
    print("antt-core SHA256", sha256(checker.read_bytes()).hexdigest())
    print("file", "SHA256", "allow", "show", "expected", *kernels, sep="\t")
    with tempfile.TemporaryDirectory() as work:
        for case in CASES:
            data = (root / case.path).read_bytes()
            want = expected(case, data)
            (Path(work) / "input.core.antt").write_bytes(data)
            got = [verdict(run(checker, work, case, k), k, case.show) for k in kernels]
            print(case.path, sha256(data).hexdigest(), case.allow or "-", case.show or "-",
                  want, *got, sep="\t")
            if any(answer != want for answer in got):
                raise ValueError(f"{case.path}: expected {want}, received {got}")
    print(f"{len(CASES)} cases matched the expectations for {', '.join(kernels)}")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--checker", type=Path, required=True)
    parser.add_argument("--root", type=Path, default=ROOT, help="source checkout")
    parser.add_argument("--new-only", action="store_true", help="Mac replay without the proved kernel")
    args = parser.parse_args()
    check(args.checker.resolve(strict=True), args.root, ("new",) if args.new_only else ("new", "proved"))
