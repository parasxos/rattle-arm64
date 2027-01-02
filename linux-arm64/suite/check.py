#!/usr/bin/env python3
# SPDX-License-Identifier: Apache-2.0
"""Check a record of the suite on ARM64 Linux against the BUILD files, and compare its totals with the Mac's.

  check.py [RESULTS]      default: the committed record beside this file

It then changes the record in five ways, and each change has to be refused. Nothing is compiled or run.
"""
import argparse, collections, copy, json, sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.dont_write_bytecode = True
sys.path.insert(0, str(HERE))
import run as linux
from run import mac, corpus

CLASSES = ("pass", "expected crash", "timeout", "fail", "not built", "architecture restriction",
           "resource restriction", "refused limit")


def problems(suite, items, record, reasons, runs):
    wrong, used = [], set()
    for mode, rows in record.items():
        wanted = [name for name, _, _, modes, _ in items if mode in modes]
        if [it["test"] for it in rows] != wanted:
            wrong.append(f"{mode}: the lines aren't the labels of the BUILD files")
        left = {name: why for name, _, _, modes, why in items if why}
        for row in rows:
            name, outcome = row["test"], row["outcome"]
            test = suite.tests.get(name)
            if row["class"] not in CLASSES:
                wrong.append(f"{mode} {name}: class {row['class']}")
            if outcome == "excluded":
                if name not in left or row["reason"] != left[name]:
                    wrong.append(f"{mode} {name}: left out without the inventory's reason")
            elif outcome == "pass":
                if row["passed"] != f"{runs}/{runs}" or name in left:
                    wrong.append(f"{mode} {name}: passed without {runs} of {runs} runs")
                elif row["kind"] != "crate tests":
                    rule = test["rule"]
                    output = rule.get("output")
                    expect = suite.fixture(test["package"], output).read_bytes() if output else b""
                    digest = corpus.digest(expect) if expect else "-"
                    if (row["status"], row["stdout_sha256"]) != (str(rule["status"]), digest):
                        wrong.append(f"{mode} {name}: passed with another status or output than declared")
                    if (row["class"] == "expected crash") != (rule["status"] >= 128):
                        wrong.append(f"{mode} {name}: wrongly classed")
            elif outcome in ("fail", "not built"):
                if (name, mode) not in reasons:
                    wrong.append(f"{mode} {name}: {row['class']} without a reason")
                used.add((name, mode))
            else:
                wrong.append(f"{mode} {name}: {outcome}")
    wrong += [f"{mode} {name}: a reason, but it didn't fail" for name, mode in sorted(set(reasons) - used)
              if mode in record]
    return wrong


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("results", nargs="?", type=Path, default=HERE / "results")
    args = parser.parse_args()
    suite = mac.Suite()
    items = list(linux.inventory(suite, False))
    about = corpus.load(args.results / "about.json")
    record = {mode: mac.table(args.results / f"{mode}.tsv") for mode in linux.MODES}
    reasons = mac.explained(HERE / "reasons.tsv")
    wrong = problems(suite, items, record, reasons, about["runs"])
    print(f"sources {about['revision']}, compiler {about['compiler'][:16]}, kernel {about['kernel']}, "
          f"{about['page_size']} byte pages")
    for mode, rows in record.items():
        counts = collections.Counter(it["class"] for it in rows)
        print(f"{mode}: {len(rows)} labels = " + " + ".join(f"{counts[it]} {it}" for it in CLASSES if counts[it]))
    # The two systems, label by label. The Mac's record is of an earlier tree, so some labels are on one side only.
    labels = lambda tables: {it["test"] for rows in tables for it in rows}
    macs = {mode: mac.table(mac.RESULTS / f"{mode}.tsv") for mode in record}
    here_all, mac_all = labels(record.values()), labels(macs.values())
    print(f"labels: {len(here_all)} here, {len(mac_all)} in the Mac's record, {len(here_all & mac_all)} in both")
    print("  only here (newer tests): " + (", ".join(sorted(here_all - mac_all)) or "none"))
    print("  only in the Mac's record: " + (", ".join(sorted(mac_all - here_all)) or "none"))
    for mode, rows in record.items():
        other = {it["test"]: it["outcome"] for it in macs[mode]}
        here = {it["test"]: it["outcome"] for it in rows}
        pairs = collections.Counter((here[it], other[it]) for it in here if it in other)
        print(f"{mode}, by outcome on both: " + ", ".join(
            f"Linux {one} and Mac {two} {n}" for (one, two), n in sorted(pairs.items())))

    def plant(what, change):
        changed = copy.deepcopy(record)
        change(changed["baseline"])
        found = [it for it in problems(suite, items, changed, reasons, about["runs"]) if it not in wrong]
        print(f"control {what}: " + (f"refused ({found[0]})" if found else "NOT REFUSED"))
        return bool(found)

    def first(rows, test):
        return next(it for it in rows if test(it))

    passing = lambda it: it["outcome"] == "pass" and it["kind"] == "program"
    refused = [
        plant("a label dropped", lambda rows: rows.pop(100)),
        plant("another status", lambda rows: first(rows, passing).update(status="9")),
        plant("another output", lambda rows: first(rows, passing).update(stdout_sha256="0" * 64)),
        plant("a failure with no reason", lambda rows: first(rows, passing).update(outcome="fail", **{"class": "fail"})),
        plant("a label left out", lambda rows: first(rows, passing).update(outcome="excluded", reason="slow")),
    ]
    unexplained = sum(it["outcome"] in ("fail", "not built") and (it["test"], mode) not in reasons
                      for mode, rows in record.items() for it in rows)
    print(f"unexplained failures: {unexplained}")
    print("\n".join(wrong) or "the record fits the BUILD files, and the counts add up to the inventory")
    sys.exit(bool(wrong) or not all(refused))


if __name__ == "__main__":
    main()
