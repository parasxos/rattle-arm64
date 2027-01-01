# SPDX-License-Identifier: Apache-2.0
"""Capture web marks on the serving side. Read them without running the project."""
import argparse
from collections import OrderedDict
from contextlib import closing
import json
from pathlib import Path
import sqlite3
import time

import live
from sources import declarations, sha


def location(db, digest, at):
    """The enclosing root function of a macro mark in this build's recorded text."""
    if not isinstance(at, dict):
        raise ValueError("no location recorded")
    path, line, column = (at.get(k) for k in ("file", "line", "column"))
    if (not isinstance(path, str) or Path(path).suffix != ".rt" or Path(path).is_absolute()
            or ".." in Path(path).parts or type(line) is not int or type(column) is not int):
        raise ValueError("invalid source mark")
    row = db.execute("SELECT text FROM sources WHERE digest=? AND path=?", (digest, path)).fetchone()
    if not row:
        raise ValueError("no recorded source")
    text = row[0]
    lines = text.split("\n")
    if not 1 <= line <= len(lines) or not 1 <= column <= len(lines[line - 1]):
        raise ValueError("mark outside recorded source")
    offset = sum(len(s) + 1 for s in lines[:line - 1]) + column - 1
    for name, (_, _, brace, end) in declarations(text).items():
        if brace < offset < end - 1:
            return dict(file=path, line=line, column=column, symbol=name)
    raise ValueError("no enclosing root function")


def active(db):
    row = db.execute("SELECT id,digest,program FROM versions WHERE session='main' "
                     "ORDER BY id DESC LIMIT 1").fetchone()
    if not row:
        raise ValueError("no active build")
    return row


class Recorder:
    """Called under the app lock. The page returns only an opaque mark key."""

    def __init__(self, app):
        self.project = str(app.source)
        self.marks = OrderedDict()
        app.database_rows("CREATE TABLE IF NOT EXISTS clicks (id INTEGER PRIMARY KEY AUTOINCREMENT, "
                          "record TEXT NOT NULL)")

    def attach(self, data):
        for item in data["view"]["elements"]:
            mark = (data["version"], data["source"], item["kind"], item.get("action"), item.get("at"))
            key = sha(live.encode(mark).encode())
            self.marks[key] = mark
            self.marks.move_to_end(key)
            if len(self.marks) > 4096:
                self.marks.popitem(last=False)
            item["mark"] = key

    def record(self, db, key, action=None):
        if not isinstance(key, str) or key not in self.marks:
            raise ValueError("unknown or expired mark, reload")
        version, source, kind, expected, at = self.marks[key]
        if action is not None and (kind != "button" or action != expected):
            raise ValueError("action does not match the button")
        current, digest, code = active(db)
        if (version, source) != (current, digest):
            raise ValueError("stale mark, reload")
        try:
            site = location(db, digest, at)
        except ValueError as error:
            # Unsupported or unmarked elements must not disable the running app.
            site = {"unmapped": str(error)}
        record = dict(schema="rattle.click.v1", event="click" if action else "source",
                      project=self.project, version=version, source=digest, build=sha(code),
                      kind=kind, action=action, **site)
        seq = db.execute("INSERT INTO clicks(record) VALUES (?)", (live.encode(record),)).lastrowid
        db.execute("DELETE FROM clicks WHERE id <= ?", (seq - 10000,))


def events(db, after, follow):
    while True:
        rows = db.execute("SELECT id,record FROM clicks WHERE id>? ORDER BY id LIMIT 100",
                          (after,)).fetchall()
        for after, raw in rows:
            print(live.encode(dict(json.loads(raw), sequence=after)), flush=True)
        if not rows:
            if not follow:
                return
            time.sleep(0.1)


def saved(path, number):
    found = None
    with path.open(encoding="utf-8") as file:
        for line in file:
            item = json.loads(line)
            if (not isinstance(item, dict) or item.get("schema") != "rattle.click.v1"
                    or type(item.get("sequence")) is not int or not 1 <= item["sequence"] < 2**63):
                raise ValueError("invalid click record")
            if number is None or item["sequence"] == number:
                if number is not None and found:
                    raise ValueError("duplicate click sequence")
                found = item
    if not found:
        raise ValueError("no such click")
    return found


def resolve(db, project, item):
    """Check a saved event against both the running version and the editor's files."""
    db.execute("BEGIN")
    version, digest, code = active(db)
    if (item.get("project") != str(project) or item.get("version") != version
            or item.get("source") != digest or item.get("build") != sha(code)
            or live.fingerprint(project) != digest):
        raise ValueError("stale map or different project, click again")
    row = db.execute("SELECT record FROM clicks WHERE id=?", (item["sequence"],)).fetchone()
    if not row or row[0] != live.encode({k: v for k, v in item.items() if k != "sequence"}):
        raise ValueError("unknown, expired or changed click")
    if "unmapped" in item:
        raise ValueError(item["unmapped"])
    site = location(db, digest, item)
    file = project.parent / site["file"]
    if file.resolve(strict=True) != file or site["symbol"] != item["symbol"]:
        raise ValueError("source map no longer matches")
    return dict(item, path=str(file))


def main(argv):
    cli = argparse.ArgumentParser(prog="rattle-trace", description=__doc__)
    sub = cli.add_subparsers(dest="command", required=True)
    stream = sub.add_parser("events", help="write web clicks as JSON Lines")
    stream.add_argument("--after", type=int, default=0, help="skip through this sequence")
    stream.add_argument("--follow", action="store_true", help="continue until interrupted")
    check = sub.add_parser("resolve", help="check a saved click against the current build")
    check.add_argument("marks", type=Path, help="JSON Lines from rattle-trace events")
    check.add_argument("--event", type=int, help="sequence number (default last)")
    for command in (stream, check):
        command.add_argument("--project", type=Path, default=Path("app.crates"), help="manifest or main.rt")
        command.add_argument("--db", type=Path, help="default .rattle-live.sqlite beside the project")
    args = cli.parse_args(argv)
    project = args.project.resolve(strict=True)
    path = args.db or project.parent / ".rattle-live.sqlite"
    with closing(sqlite3.connect(path.resolve(strict=True).as_uri() + "?mode=ro", uri=True)) as db:
        if not db.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='clicks'").fetchone():
            raise ValueError("start the page with rattle-live web --trace")
        if args.command == "events":
            events(db, args.after, args.follow)
        else:
            print(live.encode(resolve(db, project, saved(args.marks, args.event))))
