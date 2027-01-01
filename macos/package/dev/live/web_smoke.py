#!/usr/bin/env python3
# SPDX-License-Identifier: Apache-2.0
"""Run the installed browser starter from a fresh directory, using Chrome or Safari."""
import argparse
from contextlib import closing
import json
import os
from pathlib import Path
import select
import signal
import sqlite3
import subprocess
import sys
import tempfile

sys.path.insert(0, str(Path(__file__).resolve().parents[3] / "page"))
from browser import Browser  # noqa: E402


def counter(browser, project):
    source = project / "main.rt"

    def shown(text):
        browser.wait(f"document.body.innerText.includes({json.dumps(text)})")

    shown("count 0")
    browser.click("#source-1")
    shown("button  widgets/lib.rt:")
    browser.click("#do-add")
    shown("count 10")
    source.write_text(source.read_text().replace("STEP: u64 = 10", "STEP: u64 = 7"))
    shown("Add 7")
    browser.reload()
    shown("count 10")
    browser.click("#do-add")
    shown("count 17")
    browser.click("#undo")
    shown("Add 10")
    browser.click("#do-add")
    shown("count 27")


def canvas(browser, project):
    def shown(text):
        browser.wait(f"document.getElementById('view').innerText.includes({json.dumps(text)})")

    def ticking():
        tick = "Number(document.querySelector('#view [data-kind=text]').textContent.split(' ')[1])"
        browser.wait(f"{tick} > {browser.value(tick)}")

    browser.wait("document.querySelector('circle[r=\"5\"]') !== null", 300)
    ticking()
    display = project / "src/display.rt"
    display.write_text(display.read_text().replace("        5\n", "        9\n"))
    browser.wait("document.querySelector('circle[r=\"9\"]') !== null", 300)
    print("Nested radius changed from 5 to 9", flush=True)
    browser.click("#pause")
    browser.wait("document.querySelector('#pause').innerText === 'Resume'")
    browser.click("circle")
    source = "document.querySelector('#source').innerText.includes('circle  src/display.rt:')"
    browser.wait(source)
    browser.click("#pause")
    browser.wait("document.querySelector('#pause').innerText === 'Pause'")
    browser.click("#do-details")
    shown("Speed 7 per tick")
    browser.wait("document.querySelector('#drawing').getClientRects().length === 0")
    dependency = project / "rules/lib.rt"
    good = dependency.read_text()
    broken = good.replace("    7\n", "    missing_speed()\n")
    dependency.write_text(broken)
    line = broken.splitlines().index("    missing_speed()") + 1
    where = f"rules/lib.rt:{line}:5"
    browser.wait(f"document.querySelector('#location').innerText === '{where}'", 300)
    browser.wait("document.querySelector('#rejected').innerText.trim() === 'missing_speed()'")
    browser.wait("document.querySelector('#problem').innerText.includes('missing_speed')")
    browser.wait(source)
    browser.wait("document.querySelector('#status').innerText.includes('Still running version 2')")
    shown("Speed 7 per tick")
    ticking()
    print(f"{where} rejected, version 2 still ticking", flush=True)
    browser.click("#do-track")
    browser.wait("document.querySelector('circle[r=\"9\"]') !== null")
    dependency.write_text(good.replace("    7\n", "    3\n"))
    browser.wait("document.querySelector('#status').innerText === 'version 3'", 300)
    browser.wait("document.querySelector('#diagnostic').hidden && !document.querySelector('#problem').innerText")
    browser.click("#do-details")
    shown("Speed 3 per tick")
    ticking()


def check_ticks(project):
    with closing(sqlite3.connect(project / ".rattle-live.sqlite")) as db:
        rows = db.execute("SELECT version,action,before,after FROM journal ORDER BY id").fetchall()
    state = [0, 0, 0]
    speeds = {}
    for version, action, before, after in rows:
        if json.loads(before) != state:
            raise ValueError("state lost between actions")
        if action == "tick":
            speed = 3 if version == 3 else 7
            speeds[version] = speed
            state[0] += 1
            state[1] = (state[1] + speed) % 300
        elif action in ("track", "details"):
            state[2] = int(action == "details")
        if json.loads(after) != state:
            raise ValueError(f"{action} in version {version} gave {after}, expected {state}")
    if speeds != {1: 7, 2: 7, 3: 3}:
        raise ValueError(f"unexpected versions or speeds {speeds}")
    print(f"PASS two views, {state[0]} continuous ticks, speeds {speeds}, failed edit and recovery")


def test(prefix, work, browser_class=Browser, timed=False):
    cmd = prefix / "bin/rattle-live"
    env = {k: v for k, v in os.environ.items() if not k.startswith("PYTHON")}
    result = subprocess.run([cmd, "new", "--canvas" if timed else "--web", "web project"], cwd=work, env=env,
                            check=True, capture_output=True, timeout=30)
    project = work / "web project"
    if project / "app.crates" != work / json.loads(result.stdout)["path"]:
        raise ValueError("the web starter did not name its manifest")
    options = []
    if timed:
        # Use a custom manifest and dependency directory, like an existing app.
        (project / "motion").rename(project / "rules")
        manifest = project / "my race.crates"
        manifest.write_text((project / "app.crates").read_text().replace("motion/lib.rt", "rules/lib.rt"))
        (project / "app.crates").unlink()
        options = ["--tick", "0.3", manifest]
    browser = browser_class()
    try:
        with subprocess.Popen([cmd, "web", "--confine", *options], cwd=project, env=env,
                              stdout=subprocess.PIPE, text=True) as server:
            try:
                if not select.select([server.stdout], [], [], 30)[0]:
                    raise TimeoutError("no address from rattle-live web")
                address = server.stdout.readline().strip()
                if not address.startswith("http://127.0.0.1:"):
                    raise ValueError("no loopback address")
                browser.open(address)

                (canvas if timed else counter)(browser, project)
            finally:
                if server.poll() is None:
                    server.send_signal(signal.SIGINT)
                    try:
                        server.wait(timeout=15)
                    except subprocess.TimeoutExpired:
                        server.kill()
                        raise
            if server.returncode:
                raise RuntimeError(f"server exited with {server.returncode}")
    finally:
        browser.close()
    if timed:
        check_ticks(project)
    else:
        print("PASS web starter, source trace, state, edit, reload and undo")


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("prefix", type=Path)
    mode = cli.add_mutually_exclusive_group()
    mode.add_argument("--canvas", action="store_true", help="exercise the timed project in Chrome")
    mode.add_argument("--safari", action="store_true", help="use a Safari automation window")
    args = cli.parse_args()
    browser = Browser
    if args.safari:
        sys.path.insert(0, str(Path(__file__).resolve().parent))
        from safari import Safari
        browser = Safari
    with tempfile.TemporaryDirectory() as tmp:
        test(args.prefix.resolve(strict=True), Path(tmp).resolve(), browser, args.canvas)
