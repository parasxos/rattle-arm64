# SPDX-License-Identifier: Apache-2.0
"""Offline checks for output corruption, profiles, fallback and the frozen application trial."""
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch
import zlib

import trial as t

PROFILE = """Load Address:    0x10000
Call graph:
     6 ???  (in app)  load address 0x10000 + 0x100  [0x10100]
Sort by top of stack, same collapsed (when >= 5):
     ???  (in app)  load address 0x10000 + 0x100  [0x10100]     6
Binary images:
"""


class Trial(unittest.TestCase):
    def test_installed_defaults(self):
        original = json.loads((t.HERE / "results-20270101.json").read_text())
        checked = json.loads((t.HERE / "checked-20270101.json").read_text())
        self.assertEqual(checked["release"], original["machine"]["versions"]["ours"]["source"])
        self.assertCountEqual([row["app"] for row in checked["results"]], t.ARGS)
        for row in checked["results"]:
            self.assertEqual(row["verdict"], "Program MIR checked. No Mac process theorem covers the executable.")
            self.assertEqual(row["run"]["outcome"], "matched")
            peers = [r for r in original["results"] if r["app"] == row["app"]]
            self.assertCountEqual([r["route"] for r in peers], t.ROUTES)
            for other in peers:
                if other["route"] == "baseline":
                    self.assertEqual(row["source_sha256"], other["source_sha256"])
                for key in ("arguments", "stdin_sha256", "answer_sha256"):
                    self.assertEqual(row["run"][key], other["run"][key])

    def test_exact_stream(self):
        data = b"demo" * 100
        stream = zlib.compress(data)
        self.assertEqual(t.verify_output("compress", ["6"], data, stream), t.sha(data))
        for bad in (stream[:-1], stream + b"x", stream + stream, zlib.compress(data[:-1])):
            with self.assertRaises(ValueError):
                t.verify_output("compress", ["6"], data, bad)

    def test_correct_dimensions_wrong_pixels(self):
        with self.assertRaisesRegex(ValueError, "differs"):
            t.verify_output("demo", t.ARGS["demo"], b"", b"P6 64 36 255\n" + bytes(64 * 36 * 3))

    def test_collapsed_leaves(self):
        self.assertEqual(t.hotspots(PROFILE, 0x80), {0x80: 6})
        for bad in ("", PROFILE.replace("10100", "10101"), PROFILE.replace("0x10000 +", "0x11000 +")):
            with self.assertRaises(ValueError):
                t.hotspots(bad, 0x80)

    def test_silent_fallback(self):
        with tempfile.TemporaryDirectory() as tmp:
            folder = Path(tmp)
            (folder / "step-0.log").write_text("")
            (folder / "sample.txt").write_text(PROFILE)
            (folder / "app.elf").write_bytes(t.mode.FRAME)
            segments = {"__RRO": (128, 128, 1), "__RTEXT": (256, 64, 5), "__TEXT": (0, 128, 5)}
            with patch.object(t.macho, "layout", return_value=(segments, {})), \
                    patch.object(t.validate, "_functions", return_value=[("app::run", 128, 8, 0)]):
                with self.assertRaisesRegex(ValueError, "fell back to baseline"):
                    t.attribution(folder)

    def test_published_rows(self):
        record = json.loads((t.HERE / "results-20270101.json").read_text())
        self.assertEqual(record["flags"], t.FLAGS)
        rows = record["results"]
        self.assertEqual([(r["app"], r["route"]) for r in rows], [(a, r) for a in t.ARGS for r in t.ROUTES])
        for app in t.ARGS:
            with tempfile.TemporaryDirectory() as tmp:
                folder = Path(tmp).resolve()
                src = t.stage(folder, app)
                command, = t.commands(folder, None, Path("rattle-mac"), "mpe")
                self.assertEqual(t.digest(folder / command[1]), next(
                    r["driver_manifest_sha256"] for r in rows if r["app"] == app and r["route"] == "mpe"))
            group = [r for r in rows if r["app"] == app]
            self.assertEqual({r["source_sha256"] for r in group}, {src})
            self.assertEqual(len({r["run"]["stdout_sha256"] for r in group}), 1)
            for row in group:
                run = row["run"]
                self.assertEqual((run["outcome"], run["exit"], run["stderr_bytes"]), ("matched", 0, 0))
                self.assertEqual(run["arguments"], t.ARGS[app])
                self.assertGreater(run["wall_ns"], 0)
                self.assertGreater(row["bytes"], 0)
                if app == "compress":
                    self.assertEqual(run["answer_sha256"], t.sha(t.corpus(8)))
            profile = group[0]["profile"]
            self.assertEqual(profile["functions"]["fallback"], 0)
            self.assertTrue(profile["hot"])
            for item in profile["hot"]:
                self.assertEqual(item["generator"], "o3")
                self.assertEqual(sum(item["hits_by_offset"].values()), item["hits"])
                for pos, count in item["hits_by_offset"].items():
                    self.assertTrue(0 <= int(pos) < item["size"] and int(pos) % 4 == 0)
                    self.assertGreaterEqual(count, 5)


if __name__ == "__main__":
    unittest.main()
