# SPDX-License-Identifier: Apache-2.0
"""Exercise the inspector without rebuilding a compiler or project."""
import contextlib
import io
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

import function


class Inspection(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        d = Path(tmp.name).resolve()
        self.project = d / "app.crates"
        self.project.write_text("square square.rt std\napp main.rt std square\n")
        example = function.HERE.parent / "package/dev/test-example"
        self.program = d / "program"
        self.source = d / "square.rt"
        self.mir = d / "program.mir"
        self.image = d / "program.elf"
        for name in ("square.rt", "main.rt"):
            (d / name).write_bytes((example / name).read_bytes())
        for file in (self.program, self.image, self.mir):
            file.write_bytes(file.name.encode())
        self.entries = {"source/square": self.source, "source/app": d / "main.rt",
                        "output": self.program, "image": self.image, "verdict.mir": self.mir}
        hashes = {key: function.digest(file) for key, file in self.entries.items()}
        (d / "program.json").write_text(json.dumps({"level": "quick", "inputs": hashes}))

    def view(self, project):
        with patch.object(function.show, "disassembly", return_value="ret"), \
                patch.object(function.subprocess, "run") as node, contextlib.redirect_stderr(io.StringIO()):
            node.return_value.returncode = 0
            node.return_value.stdout = "return\n"
            return function.inspect(self.program, "square::square", source=project)

    def test_artifacts_match(self):
        text = self.view(self.project)
        self.assertIn("Build level quick", text)
        self.assertIn("pub fn square", text)
        self.assertIn("Verdict MIR square::square", text)
        self.assertNotIn("fn main()", text)

    def test_unidentified_source_only_disassembles(self):
        expected = "AArch64 Mach-O square::square\nret"
        self.assertEqual(self.view(None), expected)
        for key, path in self.entries.items():
            with self.subTest(key=key):
                original = path.read_bytes()
                path.write_bytes(original + b"\n")
                self.assertEqual(self.view(self.project), expected)
                path.write_bytes(original)

    def test_mismatched_guest_instructions_stop_inspection(self):
        with patch.object(function.show, "disassembly", side_effect=ValueError("instruction differs")):
            with self.assertRaisesRegex(ValueError, "instruction differs"):
                function.inspect(self.program, "square::square", source=self.project)


if __name__ == "__main__":
    unittest.main()
