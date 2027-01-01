#!/usr/bin/env python3
# SPDX-License-Identifier: Apache-2.0
"""A real page click, native replay and trial on a temporary counter."""
from pathlib import Path
import json
import os
import sys
import tempfile
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parent))
import explain  # noqa: E402
from browser import Browser  # noqa: E402

PREFIX = os.environ.get("RATTLE_PREFIX")


class Trace(unittest.TestCase):
    def test_complete_ordered_marks_and_private_export(self):
        secret = "9007199254740993"
        source = f"observed!(n, {secret}, saturating_add, 0)"
        texts = {"private.rt": source}
        one = f"op\t1\tprivate.rt\t1\t1\t{secret}\t0\t{secret}\n"
        complete = one + "end\t1\n"
        op, = explain.operations(complete.encode(), texts)
        self.assertEqual(op["left"], secret)
        saved = explain.receipt(2, 1, 23, 1, op, "saturating_mul", False)
        self.assertNotIn(secret, json.dumps(saved))
        self.assertNotIn("private.rt", json.dumps(saved))
        for bad in (one, complete.replace("op\t1", "op\t2"), complete.replace("end\t1", "end\t2"),
                    complete.replace("private.rt", "other.rt")):
            with self.assertRaises(ValueError):
                explain.operations(bad.encode(), texts)
        with self.assertRaises(ValueError):
            explain.operations(complete.encode(), {"private.rt": "//" + source})

    @unittest.skipUnless(PREFIX, "set RATTLE_PREFIX for the native page test")
    def test_live_trial(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        work = Path(tmp.name).resolve()
        app = explain.demo(work, PREFIX)
        path = work / "receipt.jsonl"
        app.export = path.open("x")
        self.addCleanup(app.export.close)
        server = explain.start(app)
        self.addCleanup(explain.serve.stop, server)
        browser = Browser()
        self.addCleanup(browser.close)
        browser.open(server.url)
        browser.wait("document.getElementById('status').textContent === 'version 2'", 120)
        browser.click("#do-add")
        browser.wait("document.getElementById('value-0').textContent === 'count 7'")
        browser.click("#do-add")
        browser.wait("document.getElementById('value-0').textContent === 'count 14'")
        state, step, texts = app.current(), app.last_step(), app.sources()
        self.assertEqual(state[1], "14")
        browser.click("#value-0")
        browser.wait("!document.getElementById('difference').hidden", 15)

        def field(name):
            return browser.value(f"document.getElementById('{name}').textContent")

        self.assertEqual(field("heading"), "First difference at operation 2")
        self.assertIn("5.saturating_add(2) = 7", field("operands"))
        self.assertIn("5.saturating_mul(2) = 10", field("operands"))
        self.assertIn("count 17", field("comparison"))
        self.assertEqual(field("expression"), "observed!(n, pairs, saturating_add, 2)")
        browser.click("#run")
        browser.wait("document.getElementById('outcome').textContent.startsWith('Trial showed')", 120)
        self.assertEqual(field("outcome"), "Trial showed count 17. Matches the previous build.")
        browser.click("#back")
        browser.wait("!document.getElementById('why').open")
        self.assertEqual(field("value-0"), "count 14")
        self.assertEqual((app.current(), app.last_step(), app.sources()), (state, step, texts))
        saved = json.loads(path.read_text())
        self.assertEqual(set(saved), {"schema", "version", "previous", "step", "ordinal", "line",
                                      "column", "end", "operator", "trial", "matched"})
        line = texts["award.rt"].splitlines()[saved["line"]-1]
        self.assertEqual(line[saved["column"]-1:saved["end"]-1], field("expression"))
        self.assertEqual((saved["ordinal"], saved["operator"], saved["trial"], saved["matched"]),
                         (2, "saturating_add", "saturating_mul", True))
        browser.click("#do-add")
        browser.wait("document.getElementById('value-0').textContent === 'count 21'")
        with self.assertRaisesRegex(ValueError, "page changed"):
            app.explain(step, 0, "saturating_mul")
        # Race another real action with the trial, before the final check.
        def raced_trial(*args):
            app.action("reset")
            return state[2], texts

        with patch.object(explain, "candidate", raced_trial):
            with self.assertRaisesRegex(ValueError, "page changed"):
                app.explain(app.last_step(), 0, "saturating_mul")
        self.assertEqual(app.current()[1], "0")
        self.assertEqual(json.loads(path.read_text()), saved)


if __name__ == "__main__":
    unittest.main(verbosity=2)
