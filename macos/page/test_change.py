#!/usr/bin/env python3
# SPDX-License-Identifier: Apache-2.0
"""RATTLE_PREFIX=/path/to/rattle python3 -B macos/page/test_change.py"""
import json
import os
from pathlib import Path
import shutil
import signal
import subprocess
import sys
import tempfile
import unittest

sys.dont_write_bytecode = True
HERE = Path(__file__).resolve().parent
sys.path[:0] = [str(HERE), str(HERE.parent / "keyed")]
import change  # noqa: E402
from change import live, serve  # noqa: E402
from keyed import Keyed, receipts  # noqa: E402

PREFIX = os.environ.get("RATTLE_PREFIX")


def open_project(root):
    return serve.App(root / "project/app.crates", root / "page.sqlite", PREFIX, confine=True)


def edit(path, old, new):
    text = path.read_text()
    if old not in text:
        raise ValueError(f"{path} lacks {old}")
    path.write_text(text.replace(old, new))


@unittest.skipUnless(PREFIX, "set RATTLE_PREFIX to a Rattle installation")
class Project(unittest.TestCase):
    def test_change(self):
        work = Path(tempfile.mkdtemp(prefix="rattle-change-")).resolve()
        self.addCleanup(shutil.rmtree, work, True)
        root = work / "project"
        shutil.copytree(HERE.parent / "recovery/app", root)
        # As in live/main.rt, the first build accepts the second one's data on return.
        edit(root / "main.rt", 'println!("\\"{log}\\"");',
             'let old = log.strip_prefix("v2 ").unwrap_or(&log); println!("\\"{old}\\"");')
        app = open_project(work)
        before, sources = live.fingerprint(app.source), app.sources()
        live.build(app.arguments("build", within=lambda db: app.record(db, before, sources)), before)
        app.action("first")
        initial = app.current()
        copy = Path(app.editors.add("ada")["workspace"])
        edit(copy / "main.rt", 'println!("\\"{old}\\"");', 'println!("\\"v2 {old}\\"");')
        edit(copy / "part/lib.rt", "ADA: u32 = 0", "ADA: u32 = 1")
        ticket = app.editors.build("ada")["ticket"]

        def owner(operation):
            args = [sys.executable, "-B", str(HERE / "change.py"), "--native", PREFIX,
                    "--db", str(app.database), "--effects", str(outbox), str(app.source),
                    operation, ticket]
            return json.loads(subprocess.check_output(args, timeout=60))

        outbox = work / "keyed.sqlite"
        delivery = Keyed(outbox, effects=True, confine=True)
        preview = owner("preview")
        self.assertEqual(set(preview["diff"]), {"main.rt", "part/lib.rt"})
        self.assertTrue(preview["data_changed"])
        self.assertTrue(preview["result_changed"])
        self.assertNotIn("first:000", json.dumps(preview))
        self.assertEqual((app.current(), app.sources()), (initial, sources))
        self.assertEqual(delivery.journal(), [])

        # First check exact undo without later work on an independent copy of the page.
        clone = work / "plain"
        shutil.copytree(root, clone / "project")
        shutil.copyfile(app.database, clone / "page.sqlite")
        plain = open_project(clone)
        change.change(plain, ticket, "apply")
        self.assertEqual(plain.current()[1], '"v2 first:000 "')
        change.change(plain, ticket, "undo")
        self.assertEqual((plain.current(), plain.sources()), (initial, sources))
        self.assertEqual(plain.replay(), 3)

        # The candidate is pinned to the built copy, even if the editor saves again.
        edit(copy / "part/lib.rt", "ADA: u32 = 1", "ADA: u32 = 9")
        worker = subprocess.run([sys.executable, "-B", __file__, str(work), ticket], timeout=60)
        self.assertEqual(worker.returncode, -signal.SIGKILL)
        self.assertEqual(len(app.database_rows("SELECT path FROM writes")), 2)
        self.assertIn("v2 {old}", (root / "main.rt").read_text())
        self.assertEqual((root / "part/lib.rt").read_text(), sources["part/lib.rt"])
        resumed = owner("status")
        self.assertEqual((resumed["phase"], resumed["pending"]), ("applied", []))
        self.assertEqual(owner("apply"), resumed)
        self.assertEqual(live.fingerprint(app.source), preview["candidate"])
        self.assertEqual(app.current()[1], '"v2 first:000 "')
        app.action("second")
        self.assertEqual(app.current()[1], '"v2 first:000 second:010 "')

        # Use the same binary on the project's separate keyed host. Only a local receipt.
        binary, sink = work / "app", work / "receipts"
        binary.write_bytes(app.current()[2])
        delivery.switch(binary)
        delivery.send("user", "pay", "order1")
        delivery.dispatch(receipts(sink))
        self.assertEqual(json.loads(sink.read_text()), {"id": 1, "payload": "order1"})
        sent = sink.read_bytes()

        part = root / "part/lib.rt"
        edit(part, "ADA: u32 = 1", "ADA: u32 = 2")
        changed = app.current(), app.sources()
        with self.assertRaisesRegex(ValueError, "overlap"):
            change.change(app, ticket, "undo")
        self.assertEqual((app.current(), app.sources()), changed)
        edit(part, "ADA: u32 = 2", "ADA: u32 = 1")
        edit(part, "// owner 0", "// later save")
        restored = owner("undo")
        self.assertEqual(restored["phase"], "undone")
        self.assertEqual(owner("undo"), restored)
        self.assertEqual(restored["external_effects"], {"reversible": False, "outbox": {"done": 1}})
        self.assertEqual(sink.read_bytes(), sent)
        self.assertEqual(app.current(), (initial[0], '"first:000 second:010 "', initial[2]))
        self.assertEqual(app.sources(), {**sources, "part/lib.rt": sources["part/lib.rt"].replace(
            "// owner 0", "// later save")})
        self.assertEqual(app.replay(), 4)
        self.assertIn("version 000", json.dumps(app.snapshot()["view"]))


if __name__ == "__main__":
    if len(sys.argv) == 3 and Path(sys.argv[1]).is_dir():
        app = open_project(Path(sys.argv[1]))
        app.editors.fault = lambda stage: stage == "keep-renamed" and os.kill(os.getpid(), signal.SIGKILL)
        change.change(app, sys.argv[2], "apply")
    else:
        unittest.main(verbosity=2)
