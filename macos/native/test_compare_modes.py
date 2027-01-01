#!/usr/bin/env python3
# SPDX-License-Identifier: Apache-2.0
"""Fast controls for the packaged comparison, without invoking the compiler."""
from contextlib import redirect_stderr, redirect_stdout
from io import StringIO
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import compare_modes as modes

SOURCE = "5682cfff3f6e0c4182c35f7bc048be98712c1c17"


def cli(*args):
    return subprocess.run([sys.executable, "-IB", HERE / "replay.py", "--modes", *args],
                          capture_output=True, text=True)


class Compare(unittest.TestCase):
    def test_intersection(self):
        run = cli()
        self.assertEqual(run.returncode, 0, run.stderr)
        report = json.loads(run.stdout)
        self.assertEqual(report["evidence"], {"version": "0.4.2", "source": SOURCE,
                                              "driver_checks": "archived only",
                                              "kernel_proofs_replayed": False,
                                              "application_executed": False})
        cases = report["examples"]
        self.assertEqual(set(cases), {"constant", "retry", "foreign"})
        for case in cases.values():
            self.assertFalse(case["whole_program_proved"])
            self.assertTrue(case["omissions"])
            self.assertEqual(set(case["modes"]), {"baseline", "quick", "o3"})
        for name in ("constant", "retry"):
            rows = cases[name]["modes"].values()
            self.assertEqual(len({r["verdict_mir"] for r in rows}), 1)
            self.assertEqual(len({r["output"] for r in rows}), 3)
            for row in rows:
                self.assertEqual("archived_proof" in row, name == "constant")
                self.assertTrue(row["general_gap"])
                self.assertNotIn("fresh", row)
        for level, steps in (("baseline", 220), ("quick", 230), ("o3", 210)):
            proof = cases["constant"]["modes"][level]["archived_proof"]
            self.assertEqual((proof["steps"], proof["exit_request"]), (steps, 42))
        retries = cases["retry"]["modes"]
        self.assertEqual(len(retries["quick"]["fallbacks"]), 2)
        self.assertEqual(retries["quick"]["retries"], [])
        self.assertEqual(retries["o3"]["attempt"], 3)
        self.assertEqual(set(cases["foreign"]["modes"].values()), {"generator not reached"})
        self.assertIn("foreign::declared_both", cases["foreign"]["error"])

    def test_other_kit_can_only_read_the_archive(self):
        with tempfile.TemporaryDirectory() as tmp, patch.object(modes.replay, "KIT", Path(tmp)), \
                patch.object(modes.replay, "release") as release, patch.object(modes, "fresh") as fresh:
            source = Path(tmp) / "SOURCE"
            source.write_text("0" * 40 + "\n")
            with redirect_stdout(StringIO()) as archive:
                modes.main(["--case", "foreign"])
            evidence = json.loads(archive.getvalue())["evidence"]
            self.assertEqual((evidence["version"], evidence["source"]), ("0.4.2", SOURCE))
            self.assertEqual(evidence["driver_checks"], "archived only")
            for case in modes.SOURCES:
                with self.subTest(case=case), redirect_stdout(StringIO()) as output, \
                        redirect_stderr(StringIO()) as error, self.assertRaises(SystemExit) as failure:
                    modes.main(["--fresh", "--case", case])
                self.assertEqual(failure.exception.code, 1)
                self.assertEqual(output.getvalue(), "")
                self.assertIn("--fresh requires the 0.4.2 kit", error.getvalue())
                self.assertIn(SOURCE, error.getvalue())
            release.assert_not_called()
            fresh.assert_not_called()
            source.write_text(SOURCE + "\n")
            fresh.return_value = {"result": "refused at shared MIR verdict"}
            with redirect_stdout(StringIO()) as output:
                modes.main(["--fresh", "--case", "foreign"])
            release.assert_called_once()
            fresh.assert_called_once()
            self.assertEqual(json.loads(output.getvalue())["evidence"]["driver_checks"], "fresh")

    def test_refuse_whole_program_before_fresh_work(self):
        run = cli("--fresh", "--require-whole-program")
        self.assertEqual(run.returncode, 1)
        self.assertEqual(run.stdout, "")
        self.assertIn("no whole-program proof", run.stderr)
        self.assertNotIn("Checking", run.stderr)

    def test_refuse_changed_evidence(self):
        with patch.dict(modes.RETRY, {"quick": modes.RETRY["o3"]}):
            with self.assertRaisesRegex(ValueError, "changed evidence"):
                modes.records()

    def test_distinguish_function_fallback_from_retry(self):
        manifest = modes.pinned(modes.replay.MANIFEST, modes.replay.PIN)
        rows = modes.records()["retry"]
        quick, o3 = rows["quick"], rows["o3"]
        with self.assertRaisesRegex(ValueError, "Quick fallbacks"):
            modes.checked("retry", "quick", dict(quick, fallbacks=[]), manifest)
        with self.assertRaisesRegex(ValueError, "stack retries"):
            modes.checked("retry", "o3", dict(o3, retries=[], fallbacks=[], attempt=1), manifest)
        with self.assertRaisesRegex(ValueError, "attempt history"):
            modes.checked("retry", "o3", dict(o3, attempt=1), manifest)

    def test_refuse_inconsistent_receipts_even_if_repinned(self):
        original = modes.pinned
        for key, value, reason in (("source/app", "0" * 64, "different source"),
                                   ("verdict.mir", "0" * 64, "different verdict MIR"),
                                   ("compiler", "0" * 64, "wrong compiler"),
                                   ("level", "o3", "wrong mode"),
                                   ("fallbacks", ["baseline"], "requires first attempt"),
                                   ("thread_starts", ["main"], "unexpected threads")):
            def substitute(path, digest):
                record = original(path, digest)
                if path == modes.MAC / "proofs/quick/record.json":
                    target = record if key in record else record["inputs"]
                    target[key] = value
                return record

            with self.subTest(key=key), patch.object(modes, "pinned", substitute):
                with self.assertRaisesRegex(ValueError, reason):
                    modes.records()


if __name__ == "__main__":
    unittest.main()
