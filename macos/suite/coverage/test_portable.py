# SPDX-License-Identifier: Apache-2.0
"""A pass must have a declaration, its exact output and its expected exit status."""
from hashlib import sha256
from pathlib import Path
import tempfile
import unittest

import portable


class Receipts(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.root = Path(folder.name)
        (self.root / "diagnostic").write_bytes(b"bad type\n")
        self.rows = [
            ("p", "program_test", Path("."), {"status": 7}),
            ("e", "errors_test", Path("."), {"expected": "diagnostic"}),
            ("o", "program_test", Path("."), {"o3": True}),
        ]
        self.p = ["p", "pass", "7", sha256(b"").hexdigest()]
        self.e = ["e", "pass", "1", sha256(b"bad type\n").hexdigest()]
        self.o = ["o", "skip", "-", "o3"]

    def test_exact_once(self):
        portable.check_rows(self.root, self.rows, [self.p, self.e, self.o])
        for record in ([self.p, self.o], [self.p, self.o, self.e, self.p], [self.p, self.e, ["unknown"]]):
            with self.assertRaises(ValueError):
                portable.check_rows(self.root, self.rows, record)

    def test_diagnostic_bytes(self):
        (self.root / "diagnostic").write_bytes(b"bad type")
        with self.assertRaises(ValueError):
            portable.check_rows(self.root, self.rows, [self.p, self.e, self.o])

    def test_false_pass(self):
        for row in (["o", *self.p[1:]], ["p", "pass", "0", self.p[3]], ["p", *self.o[1:]]):
            with self.assertRaises(ValueError):
                portable.check_rows(self.root, self.rows, [row, self.e, self.o] if row[0] == "p"
                                    else [self.p, self.e, row])


if __name__ == "__main__":
    unittest.main()
