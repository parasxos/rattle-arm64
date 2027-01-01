#!/usr/bin/env python3
# SPDX-License-Identifier: Apache-2.0
"""Replay the recorded trial offline, without invoking either compiler."""
import json
import unittest

from run import HERE, summary


class Trial(unittest.TestCase):
    def setUp(self):
        self.report = json.loads((HERE / "trial.json").read_text())

    def test_record(self):
        self.assertEqual(summary(self.report), self.report["summary"])

    def test_replay_followup(self):
        after = json.loads((HERE / "cached.json").read_text())
        self.assertEqual(summary(after, self.report), after["summary"])
        first = self.report["summary"]
        ratios = {name: row["median_ns"]["o3"] / row["median_ns"][row["peer"]]
                  for name, row in first.items() if row["losses"]["o3"] == 9}
        worst = max(ratios, key=ratios.get)
        self.assertEqual(worst, "spectral")
        self.assertTrue(after["summary"][worst]["within_5_percent"])
        self.assertFalse(after["summary"]["matrix"]["within_5_percent"])

    def test_reject_changed_control_or_answer(self):
        for key in ("programs", "reference"):
            after = json.loads((HERE / "cached.json").read_text())
            if key == "programs":
                after[key]["before_o3"] = "0" * 64
            else:
                after[key]["1"][3] = "0"
            with self.assertRaises(ValueError):
                summary(after, self.report)

    def test_reject_mismatch_even_in_warmup(self):
        self.report["rounds"][0]["runs"]["native"]["result"][3] = "0"
        with self.assertRaises(ValueError):
            summary(self.report)

    def test_reject_missing_round(self):
        self.report["rounds"].pop()
        with self.assertRaises(ValueError):
            summary(self.report)

    def test_reject_hidden_competitor(self):
        self.report["unavailable"]["whole"] = "too fast"
        with self.assertRaises(ValueError):
            summary(self.report)

    def test_threshold_uses_fastest_peer_on_each_case(self):
        for row in self.report["rounds"][1:]:
            for mode in ("native", "whole", "mpe", "o3"):
                row["runs"][mode]["ns"][:2] = {
                    "native": [100, 200], "whole": [200, 100],
                    "mpe": [500, 500], "o3": [105, 106]}[mode]
        results = summary(self.report)
        self.assertEqual(results["lookup"]["peer"], "native")
        self.assertEqual(results["sieve"]["peer"], "whole")
        self.assertTrue(results["lookup"]["within_5_percent"])
        self.assertFalse(results["sieve"]["within_5_percent"])


if __name__ == "__main__":
    unittest.main()
