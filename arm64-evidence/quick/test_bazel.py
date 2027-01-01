# SPDX-License-Identifier: Apache-2.0
"""Offline parser controls. These synthetic rows are never build evidence."""
from copy import deepcopy
from pathlib import Path
import sys
import tempfile
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parent))
import bazel


class Controls(unittest.TestCase):
    def setUp(self):
        self.rows, self.sources, self.log = {}, {}, ""
        for name, packages in bazel.PACKAGES.items():
            self.rows[name] = dict(xml="passed", missing=[], invalid=[], kernels=["one"], source=name,
                                   checked={k: v.split() for k, v in bazel.required(name).items()})
            self.sources[name] = name, [], 0
            self.log += f"//{bazel.BASE}{packages[0]}:{name}_test   PASSED in 1.0s\n"

    def verdict(self, log=None):
        return bazel.judge(self.rows, self.sources, self.log if log is None else log)["quick_gates"]

    def test_incomplete(self):
        self.assertEqual(self.verdict(), "passed")
        self.assertEqual(self.verdict(""), "incomplete")
        sibling = self.log.replace("aarch64/proofs/build:backend_test", "build:backend_test")
        self.assertEqual(self.verdict(sibling), "incomplete")
        row = self.rows["backend"]
        for key, value in (("kernels", ["other"]), ("source", "different"), ("xml", "missing"),
                           ("missing", ["typing"]), ("invalid", ["bad seal"])):
            with self.subTest(key=key):
                original = row[key]
                row[key] = value
                self.assertEqual(self.verdict(), "incomplete")
                row[key] = original
        row["checked"]["crate-needs"].remove("quick-executable-returns-clause-fresh")
        self.assertEqual(self.verdict(), "incomplete")

    def test_failure_overrides_pass(self):
        self.assertEqual(self.verdict(self.log + "FAIL: //compiler/backend/build/specializing:specializing_test"),
                         "failed")
        self.assertEqual(self.verdict("ERROR: /compiler/backend/build/specializing/BUILD.bazel:34"), "failed")
        self.rows["link"].update(xml="failed", source="other")
        self.assertEqual(self.verdict(), "failed")

    def test_evicted_cache(self):
        old = deepcopy(self.rows)
        row = self.rows["backend"]
        row.update(checked={}, kernels=[], missing=["crate-needs"])

        def result():
            return bazel.judge(self.rows, self.sources, self.log, {"snapshot": old})

        self.assertEqual(self.verdict(), "incomplete")
        self.assertEqual(result()["quick_gates"], "passed")
        restored = result()["gates"]["backend"]
        self.assertEqual(restored["restored_from"], "snapshot")
        self.assertEqual(restored["evicted"], ["crate-needs"])
        self.assertEqual(row["checked"], {})
        for key, value in (("xml", "missing"), ("missing", ["crate-needs", "typing"]),
                           ("kernels", ["different"]), ("invalid", ["bad seal"])):
            saved = row[key]
            row[key] = value
            self.assertEqual(result()["quick_gates"], "incomplete")
            row[key] = saved
        old["backend"]["source"] = "other"
        self.assertEqual(result()["quick_gates"], "incomplete")
        old["backend"]["xml"] = "failed"
        self.assertEqual(result()["quick_gates"], "failed")

    def test_no_splicing_or_ignored_failures(self):
        left, right = deepcopy(self.rows), deepcopy(self.rows)
        for group, key in ((left, "specs.Memory"), (right, "crate-needs")):
            group["link"]["missing"] = [key]
            del group["link"]["checked"][key]
        records = {"first": left, "second": right}
        result = bazel.judge(left, self.sources, self.log, records)
        self.assertEqual(result["quick_gates"], "incomplete")
        right["link"]["log"] = "failed"
        self.assertEqual(bazel.judge(self.rows, self.sources, self.log, records)["quick_gates"], "failed")

    def test_xml(self):
        with tempfile.TemporaryDirectory() as tmp:
            folder = Path(tmp)
            marker = "Executing tests from //p:q_test"
            (folder / "test.log").write_text(marker)
            template = ('<testsuites><testsuite name="p/q_test.sh" tests="1">'
                        '<testcase name="p/q_test.sh" status="run">{}</testcase>'
                        f'<system-out>{marker}</system-out></testsuite></testsuites>')
            for child, status in (("", "passed"), ("<skipped/>", "invalid"), ("<error/>", "failed")):
                (folder / "test.xml").write_text(template.format(child))
                self.assertEqual(bazel.xml_result(folder, "p", "q"), status)


if __name__ == "__main__":
    unittest.main()
