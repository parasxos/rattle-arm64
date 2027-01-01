#!/usr/bin/env python3
# SPDX-License-Identifier: Apache-2.0
"""Lightweight controls. No kit, compilation, AppKit window or pressure generation."""
from pathlib import Path
import subprocess
import sys
import tempfile
import time
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parent))
import pressure


class Pressure(unittest.TestCase):
    def test_windows(self):
        points = [(0, "critical"), (1.5, "warning"), (2, None), (3, "normal"), (5, "critical")]
        window = pressure.summary(1, 4, points)
        self.assertEqual(window["samples"], dict(normal=1, warning=1, critical=0))
        self.assertEqual(window["unavailable"], 1)
        self.assertEqual(window["largest_gap_seconds"], 1.5)
        empty = pressure.summary(1, 4, [(2, None)])
        self.assertEqual(sum(empty["samples"].values()), 0)
        self.assertEqual(empty["largest_gap_seconds"], 3)

    @unittest.skipUnless(sys.platform == "darwin", "requires macOS")
    def test_idle(self):
        read = pressure.reader()
        if read() is None:
            self.skipTest("pressure level unavailable")
        _, window = pressure.observe(read, lambda: time.sleep(1.2))
        self.assertGreater(sum(window["samples"].values()), 0)
        self.assertLess(window["largest_gap_seconds"], window["seconds"])
        print("Idle control only", window)

    @unittest.skipUnless(sys.platform == "darwin", "requires macOS")
    def test_missing_installation(self):
        with tempfile.TemporaryDirectory() as tmp:
            result = subprocess.run([sys.executable, "-IB", pressure.__file__, "--scenarios", tmp],
                                    capture_output=True, text=True, timeout=10)
        self.assertNotEqual(result.returncode, 0)
        self.assertEqual(result.stdout, "")
        self.assertNotIn(tmp, result.stderr)


if __name__ == "__main__":
    unittest.main()
