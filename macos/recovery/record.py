#!/usr/bin/env python3
# SPDX-License-Identifier: Apache-2.0
"""Read the last state writer and effect outcomes without starting either host."""
import argparse
from contextlib import closing, contextmanager
import hashlib
import json
from pathlib import Path
import sqlite3


@contextmanager
def snapshot(path):
    # Starting Keyed would change any interrupted send to 'review'.
    uri = path.resolve(strict=True).as_uri() + "?mode=ro"
    with closing(sqlite3.connect(uri, uri=True)) as db:
        db.execute("PRAGMA trusted_schema=OFF")
        db.execute("BEGIN")
        yield db


def page(path):
    with snapshot(path) as db:
        row = db.execute("SELECT id,digest,program FROM versions WHERE session='main' "
                         "ORDER BY id DESC LIMIT 1").fetchone()
        if not row:
            raise ValueError("no page version")
        version, source, program = row
        return dict(writer=version, source=source, program_sha256=hashlib.sha256(program).hexdigest())


def receipts(path):
    """Read the local test sink. Do not copy its contents into the report."""
    found = {}
    with path.open(encoding="utf-8") as lines:
        for line in lines:
            item = json.loads(line)
            found.setdefault(item["id"], []).append(item["payload"])
    return found


def keyed(path, key, received=None):
    with snapshot(path) as db:
        row = db.execute("SELECT version,sequence FROM keys WHERE key=?", (key,)).fetchone()
        if not row:
            raise ValueError("no stored state for this key")
        writer, sequence = row
        active = [v for v, in db.execute("SELECT version FROM active ORDER BY position")]
        columns = {row[1] for row in db.execute("PRAGMA table_info(effects)")}
        step = "sequence" if "sequence" in columns else "NULL"
        rows = db.execute(f"SELECT id,version,{step},status,why,payload FROM effects "
                          "WHERE key=? ORDER BY id", (key,))
        effects, held = [], None
        for number, version, write, status, why, payload in rows:
            item = dict(id=number, writer=version, sequence=write, status=status)
            if received is not None:
                matches = received.get(number, [])
                item["receipts"] = len(matches)
                item["mismatches"] = sum(other != payload for other in matches)
            if status == "done":
                item["confirmation"] = why if why in ("sink returned", "owner confirmed") else "unknown"
                item["next_dispatch"] = "skip"
            elif held is not None:
                item["blocked_by"] = held
                item["next_dispatch"] = "wait"
            elif status in ("sending", "review") or (status == "pending" and version not in active):
                held = number
                item["next_dispatch"] = "review"
            elif status in ("pending", "approved"):
                item["next_dispatch"] = "send"
            else:
                raise ValueError("unknown effect status")
            if status == "sending":
                item["on_restart"] = "review"
            effects.append(item)
        programs = {}
        for version in sorted({writer, active[-1]} | {item["writer"] for item in effects}):
            code, = db.execute("SELECT program FROM versions WHERE id=?", (version,)).fetchone()
            programs[str(version)] = hashlib.sha256(code).hexdigest()
        return dict(active=active[-1], writer=writer, sequence=sequence,
                    program_sha256=programs, effects=effects)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--page", type=Path, help="page database")
    parser.add_argument("--keyed", type=Path, help="keyed database")
    parser.add_argument("--key", help="one key in the keyed database")
    parser.add_argument("--receipts", type=Path, help="optional file from keyed.receipts")
    args = parser.parse_args()
    if not (args.page or args.keyed):
        parser.error("give --page or --keyed")
    if bool(args.keyed) != (args.key is not None) or (args.receipts and not args.keyed):
        parser.error("give --keyed and --key together, optionally with --receipts")
    report = {}
    try:
        if args.page:
            report["page"] = page(args.page)
        if args.keyed:
            received = receipts(args.receipts) if args.receipts else None
            report["keyed"] = keyed(args.keyed, args.key, received)
    except (OSError, sqlite3.Error, ValueError, TypeError, KeyError, IndexError):
        parser.error("cannot read the requested state or receipt file")
    print(json.dumps(report, indent=2))


if __name__ == "__main__":
    main()
