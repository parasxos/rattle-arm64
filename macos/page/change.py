#!/usr/bin/env python3
# SPDX-License-Identifier: Apache-2.0
"""Owner operations on a stopped page and one editor's staged ticket.

Preview compares the recorded sources and runs both programs confined.
Apply and undo commit the file plan with the executable and state. Resume
by opening the page again or asking for status with the same ticket.
"""
import argparse
import difflib
import hashlib
import json
from pathlib import Path
import sqlite3
import sys
import tempfile
from typing import NamedTuple

sys.dont_write_bytecode = True
import serve  # noqa: E402
import compose  # noqa: E402
import editors  # noqa: E402
import live  # noqa: E402


def effects(path):
    """Report the project's separate keyed outbox. Never claim or dispatch anything."""
    result = {"reversible": False}
    if path:
        uri = Path(path).resolve(strict=True).as_uri() + "?mode=ro"
        with live.closing(sqlite3.connect(uri, uri=True)) as db:
            result["outbox"] = dict(db.execute("SELECT status,count(*) FROM effects GROUP BY status"))
    return result


def sources(app, digest):
    """Check that the recorded texts really describe the named build."""
    tree = dict(app.database_rows("SELECT path,text FROM sources WHERE digest=?", (digest,)))
    if app.source.name not in tree:
        raise ValueError("no page sources recorded for this build")
    for path in tree:
        target = app.source.parent / path
        if (target.resolve() != target or app.source.parent not in target.parents
                or Path(path).is_absolute() or target.suffix not in editors.SUFFIXES):
            raise ValueError(f"expected a project file without links: {path}")
    with tempfile.TemporaryDirectory() as work:
        compose.write(Path(work), tree)
        if live.fingerprint(Path(work) / app.source.name) != digest:
            raise ValueError("recorded sources do not reproduce the build fingerprint")
    return tree


def plan(app, before, after, undo=False):
    old, new = sources(app, before), sources(app, after)
    if old.keys() != new.keys():
        raise ValueError("only edits to existing files can be reversed")
    if not undo and live.fingerprint(app.source) != before:
        raise ValueError("the project changed since the active build")
    writes = []
    for path, target in new.items():
        if target == old[path]:
            continue
        if path.endswith(".antt"):
            raise ValueError("proof edits are outside the build fingerprint")
        here = editors.read(app.source.parent / path)
        if here is None:
            raise ValueError(f"{path} was removed")
        if here != old[path]:
            if not undo:
                raise ValueError(f"{path} changed since the active build")
            target = editors.merge(here, old[path], target, path)
        writes.append((path, here, target, new[path]))
    return writes


def remember(app, db, editor, writes, digest):
    # The next App also drains these writes before starting the watcher.
    db.executemany("INSERT INTO writes VALUES (?,?,?,?,?)",
                   [(path, before, after, editor, base) for path, before, after, base in writes])
    db.execute("DELETE FROM watched")
    db.execute("INSERT INTO watched VALUES (?,?)", (app.compiler(), digest))


class Proposal(NamedTuple):
    editor: str
    base: int
    source: str
    candidate: str
    old: str
    migrated: str
    original: bytes
    program: bytes


def proposal(app, ticket):
    rows = app.database_rows(
        "SELECT p.editor,p.base,v.digest,p.digest,p.old,p.state,v.program,p.program "
        "FROM proposals p JOIN versions v ON v.id=p.base AND v.session=p.session "
        "WHERE p.session='main' AND p.ticket=? AND v.state=p.old "
        "AND v.id=(SELECT max(id) FROM versions WHERE session='main')", (ticket,))
    if not rows:
        raise ValueError("missing or stale proposal, stage again")
    p = Proposal(*rows[0])
    writes = plan(app, p.source, p.candidate)
    if not writes:
        raise ValueError("no source change")
    if live.transition(p.program, p.old, ["migrate"], app.timeout, True) != p.migrated:
        raise ValueError("the candidate no longer produces the staged data")
    if live.transition(p.original, p.migrated, ["migrate"], app.timeout, True) != p.old:
        raise ValueError("reverse migration would change the original data")
    return p, writes


def preview(app, ticket, action="view", show_state=False):
    p, writes = proposal(app, ticket)
    left = live.transition(p.original, p.old, [action], app.timeout, True)
    right = live.transition(p.program, p.migrated, [action], app.timeout, True)
    diff = {path: "".join(difflib.unified_diff(a.splitlines(True), b.splitlines(True), path, path))
            for path, a, b, _ in writes}
    result = dict(ticket=ticket, editor=p.editor, base=p.base, source=p.source, candidate=p.candidate,
                  diff=diff, data_changed=p.old != p.migrated, action=action, result_changed=left != right)
    if show_state:
        result.update(before=json.loads(p.old), after=json.loads(p.migrated))
    return result


def receipt(app, ticket):
    app.database_rows("CREATE TABLE IF NOT EXISTS project_changes (ticket TEXT PRIMARY KEY, "
                      "editor TEXT, base INTEGER, version INTEGER, migrated TEXT, undone INTEGER)")
    rows = app.database_rows("SELECT editor,base,version,migrated,undone FROM project_changes "
                             "WHERE ticket=?", (ticket,))
    return rows[0] if rows else None


def status(app, ticket):
    saved = receipt(app, ticket)
    if not saved:
        if not app.database_rows("SELECT 1 FROM proposals WHERE session='main' AND ticket=?", (ticket,)):
            raise ValueError("no such ticket")
        return dict(ticket=ticket, phase="staged")
    _, base, version, _, undone = saved
    active, digest = app.database_rows("SELECT id,digest FROM versions WHERE session='main' "
                                       "ORDER BY id DESC LIMIT 1")[0]
    return dict(ticket=ticket, phase="undone" if undone else "applied", base=base, version=version,
                active=active, files_match=live.fingerprint(app.source) == digest,
                pending=[p for p, in app.database_rows("SELECT path FROM writes ORDER BY path")])


def state_hash(state):
    return hashlib.sha256(state.encode()).hexdigest()


def _apply(app, ticket):
    p, writes = proposal(app, ticket)

    def commit(db):
        version = db.execute("SELECT max(id) FROM versions WHERE session='main'").fetchone()[0]
        db.execute("INSERT INTO project_changes VALUES (?,?,?,?,?,0)",
                   (ticket, p.editor, p.base, version, state_hash(p.migrated)))
        remember(app, db, p.editor, writes, p.candidate)

    live.operate(app.arguments("approve", ticket=ticket, confine=True, within=commit))


def _undo(app, ticket, saved):
    editor, base, version, migrated, _ = saved
    rows = app.database_rows("SELECT id,digest,program,state FROM versions WHERE session='main' "
                             "ORDER BY id DESC LIMIT 2")
    if [row[0] for row in rows] != [version, base]:
        raise ValueError("a different version is active")
    _, candidate, code, state = rows[0]
    _, original, _, old = rows[1]
    writes = plan(app, candidate, original, undo=True)

    def check(db, restored, action, current, previous):
        if restored != base or current != state:
            raise ValueError("version or data changed during undo")
        # A later input survives only if the new program reconstructs its exact state.
        if (state_hash(current) == migrated and previous != old or
                live.transition(code, previous, ["migrate"], app.timeout, True) != current):
            raise ValueError("undo would lose data")
        app.journal(db, restored, action, current, previous)

    def commit(db):
        event = db.execute("SELECT record FROM history WHERE session='main' "
                           "ORDER BY id DESC LIMIT 1").fetchone()[0]
        if json.loads(event)["previous"] != version:
            raise ValueError("version changed during undo")
        db.execute("UPDATE project_changes SET undone=1 WHERE ticket=?", (ticket,))
        remember(app, db, editor, writes, original)

    live.operate(app.arguments("undo", confine=True, journal=check, within=commit))


def change(app, ticket, operation):
    """Retrying a committed operation only finishes its pending file writes."""
    if operation not in ("apply", "undo", "status"):
        raise ValueError("expected apply, undo or status")
    with app.files, app.lock:
        app.editors.finish_keep()
        saved = receipt(app, ticket)
        if operation == "apply" and not saved:
            _apply(app, ticket)
        elif operation == "undo":
            if not saved:
                raise ValueError("this change has not been applied")
            if not saved[-1]:
                _undo(app, ticket, saved)
        try:
            app.editors.finish_keep()
        except live.ERRORS as error:
            app.problem = str(error)  # The database decision already stands.
        result = status(app, ticket)
        if app.problem:
            result["problem"] = app.problem
        return result


def main(native=None):
    parser = argparse.ArgumentParser(prog="rattle-live change" if native else None, description=__doc__)
    if native is None:
        parser.add_argument("--native", required=True, help="same compiler prefix as serve.py")
    else:
        parser.set_defaults(native=str(native))
    parser.add_argument("--db", type=Path)
    parser.add_argument("--effects", type=Path, help="read counts from the project's keyed database")
    parser.add_argument("--action", default="view", help="compare this action in the preview")
    parser.add_argument("--show-state", action="store_true", help="include private state in the preview")
    parser.add_argument("source", type=Path)
    parser.add_argument("operation", choices=("preview", "apply", "undo", "status"))
    parser.add_argument("ticket")
    args = parser.parse_args()
    try:
        database = args.db or args.source.parent / ".rattle-live.sqlite"
        if not database.is_file():
            raise ValueError("missing page database")
        external = effects(args.effects)
        app = serve.App(args.source, database, args.native)
        if args.operation == "preview":
            result = preview(app, args.ticket, args.action, args.show_state)
        else:
            result = change(app, args.ticket, args.operation)
        print(live.encode(dict(result, external_effects=external)))
    except live.ERRORS as error:
        print(str(error), file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
