#!/usr/bin/env python3
# SPDX-License-Identifier: Apache-2.0
"""Negative controls for the frozen selection and the focused run."""
import unittest
from unittest.mock import patch

import sample


class TestSample(unittest.TestCase):
    def test_duplicates(self):
        with patch.object(sample, "NAMED", [sample.NAMED[0]] * 2):
            with self.assertRaisesRegex(ValueError, "duplicate selection"):
                sample.report()

    def test_false_pass(self):
        def changed(path):
            rows = original(path)
            if path.name == "quick.tsv":
                next(row for row in rows if row["test"] == "library/net:options")["outcome"] = "pass"
            return rows

        original = sample.table
        with patch.object(sample, "table", changed):
            with self.assertRaisesRegex(ValueError, "false pass"):
                sample.report()

    def test_kit_run(self):
        text = (sample.HERE / "run.txt").read_text()
        sample.check_run(text)
        for old, new in (("quick", "baseline"), ("darwin", "original"), ("EILSEQ", "EINVAL"),
                         ("arm64", "x86"), ("original\t1", "original\t0"), ("\t0\t", "\t0\t1")):
            with self.subTest(old=old), self.assertRaises(ValueError):
                sample.check_run(text.replace(old, new, 1))


if __name__ == "__main__":
    unittest.main()
