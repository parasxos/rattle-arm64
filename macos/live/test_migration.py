#!/usr/bin/env python3
# SPDX-License-Identifier: Apache-2.0
"""Change live sessions together and undo the change after more actions."""
from concurrent.futures import ThreadPoolExecutor
import os
from pathlib import Path
import subprocess
import sys
import threading
import time
import unittest
from unittest import mock

HERE = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(HERE))
import live  # noqa: E402
import test_live  # noqa: E402

PREFIX = os.environ.get("RATTLE_LIVE_NATIVE")


class Migration(unittest.TestCase):
    cli = test_live.LiveTests.cli

    def setUp(self):
        test_live.LiveTests.setUp(self)
        self.database = self.work / ".rattle-live.sqlite"
        self.names = ("busy", "idle")

    def states(self):
        return [self.cli("--session", name, "status", "--show-state")["state"]
                for name in self.names]

    def traces(self):
        return [self.cli("--session", name, "trace")["events"] for name in self.names]

    @unittest.skipUnless(PREFIX, "set RATTLE_LIVE_NATIVE to a bootstrap installation")
    def test_request_in_flight(self):
        for name in ("first", "second"):
            subprocess.run([sys.executable, "-B", HERE / "bootstrap/build.py", PREFIX,
                            HERE / "keyed/demo" / (name + ".rt"), "-o", self.work / name],
                           check=True, timeout=180)
        busy = ("--session", "busy")
        first = self.cli(*busy, "load", self.work / "first")
        self.cli(*busy, "send", "add")
        fork = self.cli(*busy, "fork", "idle")
        self.assertEqual(self.states(), [1, 1])

        # Observe the real SQLite lock attempt. The other process already has
        # the write lock and its Rattle program is waiting for our file.
        attempted = threading.Event()
        setup = live.setup

        def observe(db):
            def statement(sql):
                if sql == "BEGIN IMMEDIATE":
                    attempted.set()
            db.set_trace_callback(statement)
            setup(db)

        gate = self.work / "gate"
        with ThreadPoolExecutor(max_workers=2) as pool:
            request = pool.submit(self.cli, *busy, "--timeout", "20", "send", "add", gate)
            try:
                deadline = time.monotonic() + 10
                while not gate.with_suffix(".started").exists():
                    if request.done():
                        self.fail(request.result())
                    self.assertLess(time.monotonic(), deadline, "request did not start")
                    time.sleep(0.01)
                with mock.patch.object(live, "setup", observe):
                    change = pool.submit(live.migrate_sessions, self.database,
                                         self.names, self.work / "second")
                    self.assertTrue(attempted.wait(5), "migration did not reach SQLite")
                    self.assertFalse(request.done() or change.done())
            finally:
                gate.touch()
            answer = request.result(timeout=15)
            events = change.result(timeout=15)

        self.assertEqual(answer["version"], first["version"])
        self.assertLess(answer["sequence"], events[0]["sequence"])
        self.assertEqual([e["previous"] for e in events], [first["version"], fork["target_version"]])
        self.assertEqual(self.states(), [[2], [1]])
        edit = self.cli(*busy, "send", "add")
        self.assertEqual(edit["version"], events[0]["version"])
        self.assertEqual(self.states(), [[102], [1]])
        undone = live.undo_migration(self.database, events)
        self.assertEqual([e["version"] for e in undone], [e["previous"] for e in events])
        self.assertEqual(self.states(), [102, 1])
        old, idle = self.traces()
        # The entire history since the fork contains just one application on
        # the old code. Neither migration added a second copy of the request.
        self.assertEqual([e for e in old if e["sequence"] > fork["sequence"]],
                         [answer, events[0], edit, undone[0]])
        self.assertEqual(idle, [events[1], undone[1]])
        self.cli(*busy, "send", "add")
        self.assertEqual(self.states(), [103, 1])

    @unittest.skipUnless(test_live.CC, "C compiler unavailable")
    def test_failure_on_second_session_is_atomic(self):
        for style in (1, 2):
            subprocess.run([test_live.CC, f"-DSTYLE={style}", "-x", "c", "-", "-o",
                            self.work / str(style)], input=test_live.FIXTURE, text=True,
                           check=True, timeout=30)
        self.cli("--session", "busy", "load", self.work / "1")
        self.cli("--session", "busy", "fork", "idle")
        before = self.traces()
        with self.assertRaisesRegex(ValueError, "no active version"):
            live.migrate_sessions(self.database, ["busy", "missing"], self.work / "2")
        self.assertEqual(self.traces(), before)
        self.assertEqual(self.states(), [0, 0])
        events = live.migrate_sessions(self.database, self.names, self.work / "2")
        self.cli("--session", "busy", "send", "win")
        self.cli("--session", "idle", "send", "reject")  # old executable refuses 82
        before = self.traces()
        with self.assertRaisesRegex(ValueError, "action failed"):
            live.undo_migration(self.database, events)
        self.assertEqual(self.traces(), before)
        self.assertEqual(self.states(), [{"score": 2}, {"score": 82}])
        self.cli("--session", "idle", "send", "win")
        self.cli("--session", "idle", "load", self.work / "2")
        before = self.traces()
        with self.assertRaisesRegex(ValueError, "activation changed"):
            live.undo_migration(self.database, events)
        self.assertEqual(self.traces(), before)
        self.assertEqual(self.states(), [{"score": 2}, {"score": 84}])


if __name__ == "__main__":
    unittest.main(verbosity=2)
