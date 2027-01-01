#!/usr/bin/env python3
# SPDX-License-Identifier: Apache-2.0
"""A crash after a receipt, a private field and a trial that tries to write a file."""
import hashlib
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
MACOS = HERE.parent
sys.path[:0] = [str(MACOS / "keyed"), str(MACOS / "page")]
import keyed  # noqa: E402
import serve  # noqa: E402
from serve import live  # noqa: E402

PREFIX = os.environ.get("RATTLE_PREFIX")
KEY = "test-key"
PRIVATE = "sample-recipient"


def crash(work):
    def interrupted(stage, number):
        if stage == "before-confirm" and number == 2:
            os.kill(os.getpid(), signal.SIGKILL)

    store = keyed.Keyed(work / "keyed.sqlite", effects=True)
    store.switch(work / "old")
    store.send(KEY, "pay")
    store.switch(work / "new")
    store.send(KEY, "pay")
    store.send(KEY, "pay")
    store.switch(work / "old")  # Active revision differs from the writer.
    store.dispatch(keyed.receipts(work / "receipts"), interrupted)


@unittest.skipUnless(PREFIX, "set RATTLE_PREFIX to a Rattle installation")
class Recovery(unittest.TestCase):
    def test_record(self):
        with tempfile.TemporaryDirectory(prefix="rattle-record-") as directory:
            self.check(Path(directory).resolve())

    def check(self, work):
        source = work / "project/app.crates"
        shutil.copytree(MACOS / "page/demo/page", source.parent / "page")
        shutil.copy(HERE / "record.rt", source.parent)
        source.write_text("page page/lib.rt std\napp record.rt std page\n")
        shutil.copy(MACOS / "keyed/demo/payments.rt", work)
        for src, name in ((work / "payments.rt", "old"), (source, "new")):
            subprocess.run([sys.executable, "-B", MACOS / "bootstrap/build.py", PREFIX,
                            src, "-o", work / name], timeout=600, check=True)

        page, database, sink = work / "page.sqlite", work / "keyed.sqlite", work / "receipts"
        app = serve.App(source, page, PREFIX, confine=True)
        digest = live.fingerprint(source)
        live.install(app.arguments("load"), work / "new", digest)
        app.action("visit")
        self.assertEqual(app.snapshot()["view"]["elements"][0]["text"], PRIVATE)
        for viewer in (app, serve.App(source, page, PREFIX)):
            shown = viewer.shown("")
            self.assertNotIn(PRIVATE, json.dumps(shown))
            self.assertNotIn("state", shown)
            hidden, public = shown["view"]["elements"]
            self.assertEqual((hidden["text"], hidden["hidden"], public["text"]),
                             (serve.HIDDEN, True, "visits 1"))

        result = subprocess.run([sys.executable, "-B", __file__, "child", work], timeout=90)
        self.assertEqual(result.returncode, -signal.SIGKILL)

        def report():
            output = subprocess.check_output([sys.executable, "-B", HERE / "record.py", "--page", page,
                                              "--keyed", database, "--key", KEY, "--receipts", sink],
                                             text=True, timeout=30)
            self.assertNotIn(KEY, output)
            self.assertNotIn(PRIVATE, output)
            return json.loads(output)

        interrupted = report()
        record = interrupted["keyed"]
        self.assertEqual(interrupted["page"]["writer"], app.current_version())
        self.assertEqual(interrupted["page"]["source"], digest)
        self.assertEqual((record["active"], record["writer"], record["sequence"]), (3, 2, 3))
        new = hashlib.sha256((work / "new").read_bytes()).hexdigest()
        self.assertEqual(record["program_sha256"]["2"], new)
        self.assertEqual(interrupted["page"]["program_sha256"], new)
        self.assertEqual([(i["writer"], i["sequence"], i["status"], i["receipts"])
                          for i in record["effects"]], [(1, 1, "done", 1), (2, 2, "sending", 1),
                                                       (2, 3, "pending", 0)])
        self.assertEqual(record["effects"][1]["on_restart"], "review")
        self.assertEqual(record["effects"][2]["blocked_by"], 2)
        self.assertEqual(interrupted, report())  # Reading did not recover or send.

        store = keyed.Keyed(database, effects=True)
        self.assertEqual(store.stored(KEY), (2, "3", 3))
        store.dispatch(keyed.receipts(sink))
        held = report()
        self.assertEqual([i["status"] for i in held["keyed"]["effects"]], ["done", "review", "pending"])

        target = work / "attempt"
        control = subprocess.run([work / "new", "fail", target], input="3\n", capture_output=True,
                                 text=True, timeout=30)
        self.assertEqual((control.returncode, target.read_text()), (42, "trial"))
        self.assertEqual(json.loads(control.stdout)["effects"], [PRIVATE + " 4"])
        target.unlink()
        with self.assertRaisesRegex(ValueError, "action failed with status 41"):
            store.trial(work / "new", KEY, "fail", str(target))
        self.assertFalse(target.exists())
        self.assertEqual(store.stored(KEY), (2, "3", 3))
        self.assertEqual(held, report())

        # Only the owner may resolve the unknown send after checking the outside receipt.
        self.assertEqual([i["receipts"] for i in held["keyed"]["effects"]], [1, 1, 0])
        self.assertTrue(all(i["mismatches"] == 0 for i in held["keyed"]["effects"]))
        store.decide(2, "done")
        store.dispatch(keyed.receipts(sink))
        keyed.Keyed(database, effects=True).dispatch(keyed.receipts(sink))
        final = report()
        self.assertEqual([i["confirmation"] for i in final["keyed"]["effects"]],
                         ["sink returned", "owner confirmed", "sink returned"])
        self.assertEqual([json.loads(line)["id"] for line in sink.read_text().splitlines()], [1, 2, 3])
        print(json.dumps({"interrupted": interrupted, "restarted": held, "resolved": final}, indent=2))


if __name__ == "__main__":
    if sys.argv[1:2] == ["child"]:
        crash(Path(sys.argv[2]))
    else:
        unittest.main(verbosity=2)
