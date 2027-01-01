# SPDX-License-Identifier: Apache-2.0
"""Tests of call matching and the LLDB view, without starting a debugger."""
import hashlib
import json
from pathlib import Path
import struct
import tempfile
import unittest
from unittest.mock import Mock

import lines
import rattle_lldb


class CallMap(unittest.TestCase):
    def setUp(self):
        self.text = (Path(__file__).parent / "example/nested.rt").read_text()
        self.edges = {"app::main": ["app::outer"], "app::outer": ["app::adjust"],
                      "app::adjust": ["app::leaf"], "app::leaf": []}

    def rows(self, caller="app::adjust", optimized=False, pcs=(24,)):
        frames = [{"name": caller, "calls": [(pc, "app::leaf") for pc in pcs]}]
        return lines.locations(self.text, self.edges, frames, optimized)

    def test_bl(self):
        # Forward call, B (not BL), backward call.
        code = struct.pack("<III", 0x94000004, 0x14000004, 0x97fffffc)
        self.assertEqual(list(lines.branches(32, code)), [(32, 48), (40, 24)])

    def test_line(self):
        self.text = self.text.replace("let next", "/* leaf(3) */ let next")
        row, = self.rows()
        self.assertEqual(row, {"pc": 24, "sites": [
            {"caller": "app::adjust", "line": 10, "callee": "app::leaf"}]})

    def test_ambiguity(self):
        self.assertEqual(self.rows(pcs=(24, 28)), [])
        self.edges["app::adjust"].append("app::leaf")
        self.assertEqual(self.rows(), [])
        self.edges["app::adjust"].pop()
        self.text = self.text.replace("leaf(next)", "leaf(leaf(next))")
        self.assertEqual(self.rows(), [])

    def test_inferred_chain(self):
        self.assertEqual(self.rows("app::main"), [])
        row, = self.rows("app::main", True)
        labels = list(rattle_lldb.describe(row, {"source": "nested.rt"}, self.text.splitlines()))
        self.assertIn("physical app::main nested.rt:20", labels[0])
        self.assertIn("inlined (inferred) app::outer nested.rt:15", labels[1])
        self.assertIn("inlined (inferred) app::adjust nested.rt:10", labels[2])
        self.edges["app::outer"].append("app::leaf")
        self.assertEqual(self.rows("app::main", True), [])

    def test_stale_map(self):
        with tempfile.TemporaryDirectory() as work:
            app = Path(work) / "app"
            app.write_bytes(b"program")
            src = Path(work) / "source.rt"
            src.write_text(self.text)
            data = {"source": str(src), "program_sha256": hashlib.sha256(app.read_bytes()).hexdigest(),
                    "source_sha256": hashlib.sha256(src.read_bytes()).hexdigest()}
            app.with_suffix(".lines.json").write_text(json.dumps(data))
            target = Mock()
            target.GetExecutable.return_value.GetDirectory.return_value = work
            target.GetExecutable.return_value.GetFilename.return_value = "app"
            self.assertEqual(rattle_lldb.load(target)[0], data)
            src.write_text("// changed")
            with self.assertRaisesRegex(ValueError, "changed"):
                rattle_lldb.load(target)
            src.write_text(self.text)
            app.write_bytes(b"other")
            with self.assertRaisesRegex(ValueError, "changed"):
                rattle_lldb.load(target)

    def test_cycle(self):
        self.edges["app::outer"] = []
        self.edges["app::leaf"].append("app::adjust")
        self.assertEqual(self.rows("app::main", True), [])


if __name__ == "__main__":
    unittest.main()
