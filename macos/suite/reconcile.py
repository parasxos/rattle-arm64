#!/usr/bin/env python3
# SPDX-License-Identifier: Apache-2.0
"""Join the recorded three-mode suite with the declared Mac runs of the common set."""
import collections
import contextlib
import csv
import sys
from types import SimpleNamespace

import suite
from suite import corpus, levels


def verify_inputs(tree, cases):
    """Check the files against the frozen upstream hashes in both recorded trees."""
    root = suite.declared_in(tree).files.root
    for case in cases:
        fixture = case["upstream"]["stdout"]
        for item in case["sources"] + ([fixture] if fixture else []):
            path = root / item["path"]
            if path.is_symlink():
                # hashers points outside the tests/ archive into third_party/http.
                target = path.resolve().relative_to(root.resolve())
                blob = suite.git("show", f"{tree}:{target}")
                blob.check_returncode()
                data = blob.stdout
            else:
                data = path.read_bytes()
            if corpus.digest(data) != item["sha256"]:
                raise ValueError(f"{tree} {item['path']}: differs from upstream")


def observations(row, about, mode):
    """A failure's table row shows only its first failing run. Keep every distinct answer."""
    if row["outcome"] == "excluded":
        return set()
    if row["outcome"] == "pass":
        digest = row["stdout_sha256"]
        return {(int(row["status"]), corpus.digest(b"") if digest == "-" else digest)}
    detail = about["tests"][row["test"]][mode]
    first = next(run for run in detail["results"] if not run["passed"])
    out = first["stdout"]
    if (row["status"], row["stdout_bytes"], row["stdout_sha256"], row["passed"]) != (
            str(first["status"]), str(out["bytes"]), out["sha256"] if out["bytes"] else "-",
            f"{detail['passed']}/{about['runs']}"):
        raise ValueError(f"{mode} {row['test']}: failure disagrees with details.json")
    return {(run["status"], run["stdout"]["sha256"]) for run in detail["results"]}


def shown(pairs):
    return " ".join(f"{status}:{digest}" for status, digest in sorted(pairs)) or "-"


def verdict(one, two):
    if not one:
        return "excluded"
    if one != two:
        return "different"
    return "variable" if len(one) > 1 else "same"


def compare(manifest, about):
    cases = manifest["cases"]
    tree = about["sources"]
    verify_inputs(tree, cases)
    tests = suite.declared_in(tree).tests
    names = {f"//{test['package']}:{label}": name for name, test in tests.items()
             for label in test.get("declared", ())}
    reasons = suite.explained()
    checked = set()
    for mode in levels.COMPARED:
        build = corpus.load(levels.RESULTS / f"build-{mode}.json")
        raw = corpus.load(levels.RESULTS / f"raw-{mode}.json")
        if build["compiler"] != about["compiler"] or tuple(build["options"]) != levels.LEVELS[mode]:
            raise ValueError(f"{mode}: different compiler or options")
        source = build["sources"]
        if source not in checked:
            verify_inputs(source, cases)
            suite.git("diff", "--quiet", tree, source, "--", "library").check_returncode()
            checked.add(source)
        labels = [case["label"] for case in cases]
        for data in (build, raw):
            if [it["label"] for it in data["programs"]] != labels:
                raise ValueError(f"{mode}: programs differ from the common set")
        rows = {it["test"]: it for it in suite.table(suite.RESULTS / f"{mode}.tsv")}
        for case, made, result in zip(cases, build["programs"], raw["programs"]):
            name, = {names[label] for label in case["tests"]}
            row = rows[name]
            rule = tests[name]["rule"]
            protocol = {"arguments": rule["arguments"] or [corpus.SCRATCH], "ulimits": rule["ulimits"]}
            if (protocol != case["protocols"]["declared"] or rule["status"] != case["upstream"]["status"]
                    or rule["input"] or rule["variables"] or rule["signal"]):
                raise ValueError(f"{mode} {name}: different test declaration")
            if result["sha256"] != made["mach_o"]:
                raise ValueError(f"{mode} {name}: wrong executable for the common set")
            one = observations(row, about, mode)
            two = {(corpus.shell_status(run["ending"]), run["stdout"]["sha256"]) for run in result["declared"]}
            reason = reasons.get((name, mode), {}).get("reason", row["excluded_because"])
            if reason == suite.LIMIT:
                reason += " (" + ", ".join(cap for cap in rule["ulimits"] if cap in about["refused_limits"]) + ")"
            yield (manifest["upstream"]["commit"], mode, name, verdict(one, two), row["outcome"],
                   shown(one), shown(two), reason)


def main():
    with contextlib.redirect_stdout(sys.stderr):
        if suite.check(SimpleNamespace(results=suite.RESULTS, reasons=suite.REASONS)):
            return 1
    manifest = corpus.load(corpus.MANIFEST)
    about = corpus.load(suite.RESULTS / "details.json")
    writer = csv.writer(sys.stdout, delimiter="\t", lineterminator="\n")
    writer.writerow(("upstream", "mode", "test", "comparison", "suite", "suite_status_sha256",
                     "levels_status_sha256", "suite_reason"))
    totals = collections.Counter()
    for row in compare(manifest, about):
        writer.writerow(row)
        totals[row[1], row[3]] += 1
    for (mode, verdict), count in sorted(totals.items()):
        print(mode, verdict, count, file=sys.stderr)
    return any(verdict == "different" for _, verdict in totals)


if __name__ == "__main__":
    sys.exit(main())
