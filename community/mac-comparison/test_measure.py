#!/usr/bin/env python3
# SPDX-License-Identifier: Apache-2.0
"""Check interpretation and the recorded pairs without starting either compiler."""
import hashlib
import json
import unittest

from freeze import CASES, HERE, verify
from measure import classify, split_stats
from edits import summary


class Measurements(unittest.TestCase):
    def test_requires_evidence(self):
        row = dict(port="ours", case="library", mode="prove", build={"exit": 0})
        classify(row, "Program MIR checked.")
        self.assertEqual(row["outcome"], "failed")
        classify(row, "Checked multiply and the crates below it. No program or verdict.")
        self.assertEqual((row["outcome"], row["proof"]), ("checked", "crate checked"))
        row.update(case="contract", build={"exit": 1}, bytes=None)
        classify(row, "main-returns-goal")
        self.assertEqual(row["outcome"], "failed")
        row["port"] = "mpe"
        classify(row, "rattle-prove: error: no stage/wrong/src/lib.rt (see --help)")
        self.assertEqual((row["outcome"], row["proof"]), ("missing staged source", "not reached"))

    def test_stderr(self):
        trailer = "real 1.0\nuser 0.1\nsys 0.2\n  256 maximum resident set size\n"
        before = "real warning\n" + trailer
        text, stats = split_stats(before + trailer)
        self.assertEqual(text, before)
        self.assertEqual(stats[3], "256")

    def test_edits(self):
        report = json.loads((HERE / "edits-20270101.json").read_text())
        rows = report["runs"]
        self.assertEqual(summary(rows), report["summary"])
        with self.assertRaises(ValueError):
            summary(rows[:-1])
        rows[-1]["run"]["stdout_sha256"] = rows[-3]["run"]["stdout_sha256"]
        with self.assertRaises(ValueError):
            summary(rows)

    def test_record(self):
        report = json.loads((HERE / "measured-20270101.json").read_text())
        frozen = verify(HERE)
        self.assertEqual(report["machine"]["inputs"], frozen["inputs"])
        for port in ("ours", "mpe"):
            self.assertEqual(report["machine"]["versions"][port], frozen[port])
        first = [r for r in report["runs"] if r["step"] == "first"]
        self.assertEqual(len(first), 20)
        for i in range(0, len(first), 2):
            a, b = first[i:i+2]
            order = ("ours", "mpe") if i % 4 == 0 else ("mpe", "ours")
            self.assertEqual((a["port"], b["port"]), order)
            for k in ("case", "mode", "inputs"):
                self.assertEqual(a[k], b[k])
        changed = (HERE / "fixtures/caller.rt").read_bytes().replace(b"twice(5)", b"twice(6)")
        matched = set()
        edits = set()
        for row in report["runs"]:
            case, step = row["case"], row["step"]
            inputs = {k: frozen["inputs"][k] for k in CASES[case][0]}
            if step == "edit":
                self.assertEqual(case, "project")
                inputs["caller.rt"] = hashlib.sha256(changed).hexdigest()
                edits.add((row["port"], row["mode"]))
            self.assertEqual(row["inputs"], inputs)
            self.assertGreater(row["build"]["peak_rss_bytes"], 0)
            if row["outcome"] == "matched":
                self.assertEqual(row["build"]["exit"], 0)
                self.assertEqual(row["run"]["exit"], 0)
                self.assertGreater(row["bytes"], 0)
                expected = b"Hello from a Mac\n" if case == "hello" else (
                    b"10\n" if step == "first" else b"12\n")
                self.assertEqual(row["run"]["stdout_sha256"], hashlib.sha256(expected).hexdigest())
                if case == "project" and step == "first":
                    matched.add((row["port"], row["mode"]))
        self.assertEqual(edits, matched)
        self.assertEqual(len(edits), 5)


if __name__ == "__main__":
    unittest.main()
