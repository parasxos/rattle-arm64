#!/usr/bin/env python3
# SPDX-License-Identifier: Apache-2.0
"""Reproduce the fixed 43 rows from the Mac suite and the independent upstream tree."""
from collections import Counter
import csv
import io
from pathlib import Path
import sys

import run

HERE = Path(__file__).resolve().parent

sys.path.insert(0, str(HERE.parent / "suite"))
import reconcile  # noqa: E402
from suite import corpus, declared, MODES, RESULTS, declared_in, explained, left_out, table, wrongly_passed  # noqa: E402

UPSTREAM = "3237c1496bb7566637d2bacf51c67d8c984d4e56"
NAMED = ["library/net:options", "library/traits:extend_impls"]
EXTRA = ["library/io/extensions", "library/paths/tree", "library/io/many_readers",
         "library/paths/attributes", "library/net/empty"]


def selection():
    cases = {case["id"]: case for case in corpus.load(corpus.MANIFEST)["cases"]}
    rest = sorted(set(cases) - set(EXTRA) - {"library/net/options"}, key=lambda name: corpus.digest(name.encode()))
    for name in NAMED:
        yield name, "named"
    for case in EXTRA + rest[:36]:
        label = cases[case]["tests"][0]
        yield label.removeprefix("//tests/").split(".")[0], "focus" if case in EXTRA else "hash"


def inputs(tree, name):
    test = tree.tests[name]
    folder, program, rule = test["package"], test["name"], test["rule"]
    binary = tree.files.read(folder)[program]
    source, = declared.sources(tree.files, folder, binary)
    output = tree.fixture(folder, rule["output"]).read_bytes() if rule.get("output") else b""
    return source, (tree.files.root / source).read_bytes(), output, rule


def report():
    about = corpus.load(RESULTS / "details.json")
    original, recorded = declared_in(UPSTREAM + ":rattle"), declared_in(about["sources"])
    results = {mode: {it["test"]: it for it in table(RESULTS / f"{mode}.tsv")} for mode in MODES}
    reasons = explained()
    data = io.StringIO()
    write = csv.writer(data, delimiter="\t", lineterminator="\n").writerow
    write(["test", "selection", "source", "source_sha256", "expected_status", "expected_stdout_sha256",
           *MODES, "observed_status_sha256", "reason"])
    counted = Counter()
    seen = set()
    for name, why in selection():
        if name in seen:
            raise ValueError(f"{name}: duplicate selection")
        seen.add(name)
        upstream = inputs(original, name)
        if upstream != inputs(recorded, name):
            raise ValueError(f"{name}: source, output or invocation changed")
        path, source, output, rule = upstream
        answers, counts, notes = set(), [], set()
        for mode, rows in results.items():
            row, test = rows[name], recorded.tests[name]
            outcome = row["outcome"]
            if row["excluded_because"] != left_out(test, about) or (
                    (outcome == "excluded") != (row["excluded_because"] != "-")):
                raise ValueError(f"{mode} {name}: wrong exclusion")
            if outcome == "pass":
                if wrongly_passed(original, test, row, about["runs"]):
                    raise ValueError(f"{mode} {name}: false pass")
            elif outcome == "fail":
                notes.add(reasons[name, mode]["reason"])
            elif outcome == "excluded":
                refused = set(rule["ulimits"]) & set(about["refused_limits"])
                notes.add(row["excluded_because"] + " " + ", ".join(sorted(refused)))
            else:
                raise ValueError(f"{mode} {name}: unexpected {outcome}")
            answers.add(reconcile.shown(reconcile.observations(row, about, mode)))
            counts.append(row["passed"])
            counted[mode, outcome] += 1
        if len(answers) != 1:
            raise ValueError(f"{name}: generator results diverged")
        write([name, why, path, corpus.digest(source), rule["status"], corpus.digest(output),
               *counts, answers.pop(), " ".join(sorted(notes)) or "-"])
    if len(seen) != 43:
        raise ValueError("the selection changed size")
    for mode in MODES:
        print(mode, *(f"{counted[mode, state]} {state}" for state in ("pass", "fail", "excluded")), file=sys.stderr)
    return data.getvalue()


def check_run(text):
    """Check all rows of the second, smaller kit run without launching a compiler."""
    lines = text.splitlines()
    if len(lines) < 4 or lines[3] != "mode\tcase\tsource\texit\tstdout_sha256\tsource_sha256":
        raise ValueError("unexpected run header")
    if lines[0] != ("arm64 27.3 kit 5682cfff3f6e0c4182c35f7bc048be98712c1c17 "
                    "host 6021289df967dd6fa3c72d20e9d9232014cf8805835367e63a300f18463784d8"):
        raise ValueError("unexpected kit or host")
    if lines[1:3] != ["multicast EADDRNOTAVAIL", "ff EILSEQ, z created"]:
        raise ValueError("unexpected native result")
    rows = list(csv.reader(lines[4:], delimiter="\t"))
    expected = [[mode, str(path.relative_to(run.LIB)), kind, str(status), corpus.digest(output), corpus.digest(data)]
                for mode in run.MODES for path, kind, data, status, output in run.cases()]
    if rows != expected:
        raise ValueError("kit run differs from the original and Darwin fixtures")


if __name__ == "__main__":
    if sys.argv[1:] == ["--check"]:
        if report() != (HERE / "sample.tsv").read_text():
            sys.exit("sample.tsv differs from the records")
        check_run((HERE / "run.txt").read_text())
    elif len(sys.argv) == 1:
        sys.stdout.write(report())
    else:
        sys.exit("usage: sample.py [--check]")
