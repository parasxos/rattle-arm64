#!/usr/bin/env python3
# SPDX-License-Identifier: Apache-2.0
"""Drive installed tools from a fresh project with real mouse clicks in headless Chrome.

  RATTLE_PREFIX=/path/to/preview python3 -IB macos/trace/test_clicks.py
"""
from contextlib import closing
import hashlib
import json
import os
from pathlib import Path
import select
import signal
import sqlite3
import subprocess
import sys
import tempfile
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "page"))
from browser import Browser  # noqa: E402

PREFIX = os.environ.get("RATTLE_PREFIX")


@unittest.skipUnless(PREFIX, "set RATTLE_PREFIX to a development kit")
class WebClicks(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.work = Path(tmp.name).resolve()
        self.project = self.work / "two crates and a page"
        self.env = {k: v for k, v in os.environ.items() if not k.startswith("PYTHON")}
        self.bin = Path(PREFIX).resolve() / "bin"
        self.env["PATH"] = f'{self.bin}:{self.bin.parent}/tools:{self.env["PATH"]}'
        subprocess.run([self.bin / "rattle-live", "new", "--web", self.project], env=self.env,
                       cwd=self.work, check=True, capture_output=True, timeout=30)

    def launch(self, *args):
        process = subprocess.Popen([self.bin / args[0], *args[1:]], cwd=self.project, env=self.env,
                                   stdout=subprocess.PIPE, text=True)

        def stop():
            if process.poll() is None:
                process.send_signal(signal.SIGINT)
                try:
                    process.wait(15)
                except subprocess.TimeoutExpired:
                    process.kill()
                    process.wait()
            process.stdout.close()

        self.addCleanup(stop)
        return process

    def trace(self, *args, error=None):
        answer = subprocess.run([self.bin / "rattle-trace", *args], cwd=self.project, env=self.env,
                                text=True, capture_output=True, timeout=30)
        if error:
            self.assertNotEqual(answer.returncode, 0)
            self.assertEqual(answer.stdout, "")
            self.assertIn(error, answer.stderr)
        else:
            self.assertEqual(answer.returncode, 0, answer.stderr)
        return answer.stdout

    def read(self, process):
        self.assertTrue(select.select([process.stdout], [], [], 30)[0], "no live output")
        line = process.stdout.readline()
        self.assertTrue(line, "command stopped")
        return line

    def test_click_and_rebuild(self):
        server = self.launch("rattle-live", "web", "--confine", "--trace")
        url = self.read(server).strip()
        self.assertTrue(url.startswith("http://127.0.0.1:"))
        browser = Browser()
        self.addCleanup(browser.close)
        browser.open(url)
        browser.wait("document.body.innerText.includes('count 0')", 180)
        stream = self.launch("rattle-trace", "events", "--follow")
        browser.value("api('/api/state').then(x => window.previousMark = x.view.elements[1].mark)")
        browser.click("#do-add")
        browser.wait("document.body.innerText.includes('count 10')")
        first = self.read(stream)
        saved = self.project / "clicks.jsonl"
        saved.write_text(first)
        self.assertEqual(self.trace("events"), first)
        item = json.loads(first)
        button = self.project / "widgets/lib.rt"
        expected = [n for n, s in enumerate(button.read_text().splitlines(), 1) if "button!(" in s]
        self.assertEqual(set(item), {"schema", "event", "kind", "action", "project", "file",
                                     "line", "column", "symbol", "version", "build", "source", "sequence"})
        self.assertEqual((item["event"], item["action"], item["kind"]), ("click", "add", "button"))
        self.assertEqual((item["file"], item["line"], item["symbol"]), ("widgets/lib.rt", expected[0], "stepper"))
        self.assertEqual(item["column"], 5)
        self.assertEqual(item["project"], str(self.project / "app.crates"))
        with closing(sqlite3.connect(self.project / ".rattle-live.sqlite")) as db:
            version, code, digest = db.execute("SELECT id,program,digest FROM versions").fetchone()
        self.assertEqual((item["version"], item["source"], item["build"]),
                         (version, digest, hashlib.sha256(code).hexdigest()))
        self.assertEqual(json.loads(self.trace("resolve", saved)), dict(item, path=str(button)))
        print("Resolved", first.strip(), flush=True)
        changed = self.work / "changed.jsonl"
        changed.write_text(json.dumps(dict(item, symbol="card")))
        self.trace("resolve", changed, error="changed click")
        browser.click("#source-2")
        browser.wait("document.getElementById('source').textContent.includes('Reset')")
        second = self.read(stream)
        self.assertEqual(self.trace("events", "--after", "1"), second)
        self.assertEqual(json.loads(second)["symbol"], "main")
        self.assertEqual(json.loads(second)["event"], "source")
        browser.click("#source-3")
        third = self.read(stream)
        self.assertIn("unmapped", json.loads(third))
        saved.write_text(first + second + third)
        self.trace("resolve", saved, error="no location recorded")
        self.assertEqual(json.loads(self.trace("resolve", saved, "--event", "1")), dict(item, path=str(button)))
        main = self.project / "main.rt"
        main.write_text(main.read_text().replace("STEP: u64 = 10", "STEP: u64 = 7"))
        browser.wait("document.body.innerText.includes('Add 7')", 180)
        self.trace("resolve", saved, "--event", "1", error="stale map")
        late = browser.value("api('/api/action', {action:'add', mark:window.previousMark})"
                             ".then(() => 'accepted', e => e.message)")
        self.assertIn("stale mark", late)
        self.assertEqual(self.trace("events", "--after", "3"), "")
        browser.click("#do-add")
        browser.wait("document.body.innerText.includes('count 17')")
        new = json.loads(self.read(stream))
        self.assertNotEqual(new["version"], item["version"])
        self.assertNotEqual(new["build"], item["build"])
        self.assertEqual(new["line"], item["line"])
        saved.write_text(self.trace("events"))
        self.assertEqual(json.loads(self.trace("resolve", saved)), dict(new, path=str(button)))
        print("Refused stale click after rebuild, resolved", json.dumps(new), flush=True)

        # A saved mark works after shutdown, until the editor changes the file.
        server.send_signal(signal.SIGINT)
        self.assertEqual(server.wait(15), 0)
        self.assertEqual(json.loads(self.trace("resolve", saved)), dict(new, path=str(button)))
        button.write_text("\n" + button.read_text())
        self.trace("resolve", saved, error="stale map")


if __name__ == "__main__":
    unittest.main(verbosity=2)
