# SPDX-License-Identifier: Apache-2.0
"""Check choices without building a compiler."""
import itertools
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

import mode


class Choices(unittest.TestCase):
    def test_graph(self):
        crates = [("core", None, ()), ("helper", None, ("core",)), ("app", None, ("core", "helper"))]
        for a, b, c in itertools.product(mode.NATIVE, repeat=3):
            values = dict(core=a, helper=b, app=c)
            args = [f"{k}={v}" for k, v in values.items()]
            if a == "baseline" or (b == "baseline" and c != b) or a == b == c:
                with self.assertRaises(ValueError):
                    mode.selection(crates, args)
            else:
                self.assertEqual(mode.selection(crates, args), values)
        for args in (["app=o3", "app=baseline"], ["unknown=quick"], ["app=llvm"]):
            with self.assertRaises(ValueError):
                mode.selection(crates, args)

    def test_refusals(self):
        with tempfile.TemporaryDirectory() as tmp:
            src, out = Path(tmp) / "main.rt", Path(tmp) / "app"
            src.write_text("fn main() {}")
            for flags, message in [
                    ("-g llvm", "no proof path"),
                    ("-g mixed", "no proof path"),
                    ("-g quick -g o3", "single generator"),
                    ("-g o3 --unproved", "checked O3"),
                    ("-g quick --crate helper=o3", "needs --generator mixed"),
                    ("", "new output file")]:
                if not flags:
                    out.write_bytes(b"keep")
                test = subprocess.run([sys.executable, "-IB", mode.__file__, src, "-o", out, *flags.split()],
                                      text=True, capture_output=True)
                self.assertEqual(test.returncode, 2, test.stderr)
                self.assertIn(message, test.stderr)
                self.assertEqual(test.stdout, "")
                if flags:
                    self.assertFalse(out.exists())
            self.assertEqual(out.read_bytes(), b"keep")


if __name__ == "__main__":
    unittest.main()
