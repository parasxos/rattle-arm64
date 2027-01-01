#!/usr/bin/env python3
# SPDX-License-Identifier: Apache-2.0
"""Run the offline handoff locally or use --send FILE and --receive FILE on two Macs."""
import argparse
import hashlib
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

sys.dont_write_bytecode = True
import exchange  # noqa: E402
from exchange import live, serve  # noqa: E402
from test_change import edit  # noqa: E402

HERE = Path(__file__).resolve().parent
PREFIX = os.environ.get("RATTLE_PREFIX")
INSTALLED = False
check = unittest.TestCase()


def project(root, action):
    source = root / "project"
    shutil.copytree(HERE.parent / "recovery/app", source)
    edit(source / "main.rt", 'println!("\\"{log}\\"");',
         'let old = log.strip_prefix("v2 ").unwrap_or(&log); println!("\\"{old}\\"");')
    app = serve.App(source / "app.crates", root / "page.sqlite", PREFIX, confine=True)
    digest, tree = live.fingerprint(app.source), app.sources()
    live.build(app.arguments("build", within=lambda db: app.record(db, digest, tree)), digest)
    app.action(action)
    return app


def owner(app, script, *args):
    if INSTALLED:
        command = [Path(PREFIX) / "bin/rattle-live", Path(script).stem]
    else:
        command = [sys.executable, "-B", HERE / script, "--native", PREFIX]
    command.extend(["--db", app.database, app.source, *args])
    return json.loads(subprocess.check_output(command, timeout=90))


def send(path):
    with tempfile.TemporaryDirectory(prefix="rattle-sender-") as work:
        app = project(Path(work).resolve(), "sender")
        copy = Path(app.editors.add("ada")["workspace"])
        edit(copy / "main.rt", 'println!("\\"{old}\\"");', 'println!("\\"v2 {old}\\"");')
        edit(copy / "part/lib.rt", "ADA: u32 = 0", "ADA: u32 = 1")
        ticket = app.editors.build("ada")["ticket"]
        reviewed = owner(app, "change.py", "preview", ticket)
        edit(copy / "part/lib.rt", "ADA: u32 = 1", "ADA: u32 = 9")
        sent = owner(app, "exchange.py", "export", path, "--ticket", ticket)
        check.assertEqual(sent["candidate"], reviewed["candidate"])
        check.assertEqual(sent["files"], ["main.rt", "part/lib.rt"])
        package = path.read_text(encoding="utf-8")
        check.assertNotIn("sender:000", package)
        check.assertNotIn(ticket, package)
        check.assertEqual(set(json.loads(package)), exchange.FIELDS)
        print(live.encode(dict(sent, exported_sha256=hashlib.sha256(path.read_bytes()).hexdigest())))


def receive(path):
    with tempfile.TemporaryDirectory(prefix="rattle-receiver-") as work:
        root = Path(work).resolve()
        app = project(root, "recipient")
        original, tree = app.current(), app.sources()
        package = json.loads(path.read_text(encoding="utf-8"))
        wrong = root / "wrong.json"
        with patch.object(live, "build") as build, patch.object(live, "transition") as run:
            for fields, reason in [
                ({"base": "0" * 64}, "wrong base"),
                ({"candidate": "0" * 64}, "candidate fingerprint"),
                ({"edits": {"../main.rt": "bad"}}, "invalid source"),
                ({"migration": {"apply": "other"}}, "unsupported change"),
                ({"program": "bytes"}, "unsupported change"),
            ]:
                wrong.write_text(json.dumps(dict(package, **fields)))
                with check.assertRaisesRegex(ValueError, reason):
                    exchange.preview(app, wrong)
            part = app.source.parent / "part/lib.rt"
            edit(part, "ADA: u32 = 0", "ADA: u32 = 2")
            with check.assertRaisesRegex(ValueError, "wrong base"):
                exchange.preview(app, path)
            part.write_text(tree["part/lib.rt"])
            build.assert_not_called()
            run.assert_not_called()
        check.assertEqual(app.editors.proposals(), [])
        preview = owner(app, "exchange.py", "preview", path)
        check.assertEqual(set(preview["diff"]), {"main.rt", "part/lib.rt"})
        check.assertTrue(preview["data_changed"] and preview["result_changed"])
        check.assertEqual((app.current(), app.sources()), (original, tree))
        ticket = preview["ticket"]
        applied = owner(app, "change.py", "apply", ticket)
        check.assertEqual((applied["phase"], applied["files_match"]), ("applied", True))
        check.assertEqual(app.current()[1], '"v2 recipient:000 "')
        check.assertEqual(live.fingerprint(app.source), package["candidate"])
        undone = owner(app, "change.py", "undo", ticket)
        check.assertEqual((undone["phase"], undone["files_match"]), ("undone", True))
        check.assertEqual((app.current(), app.sources()), (original, tree))
        check.assertEqual(app.replay(), 3)
        print(live.encode(dict(received_sha256=hashlib.sha256(path.read_bytes()).hexdigest(),
                               wrong_base="refused before build or execution", preview="unchanged",
                               apply="migrated local data", undo="restored files, program and data")))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--installed", action="store_true", help="use the installed owner commands")
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--send", type=Path)
    mode.add_argument("--receive", type=Path)
    options = parser.parse_args()
    INSTALLED = options.installed
    if not PREFIX:
        parser.error("set RATTLE_PREFIX to a Rattle installation")
    if options.send:
        send(options.send)
    elif options.receive:
        receive(options.receive)
    else:
        with tempfile.TemporaryDirectory() as folder:
            package = Path(folder) / "change.json"
            send(package)
            receive(package)
