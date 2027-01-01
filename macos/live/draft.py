# SPDX-License-Identifier: Apache-2.0
"""Line proposals against one immutable source, shared through the live database."""
import argparse
from contextlib import redirect_stdout
import difflib
import io
from pathlib import Path
import tempfile

import live


class Conflict(ValueError):
    """A safe, public explanation of a refused edit."""


class Draft:
    def __init__(self, options):
        self.options = options
        self.source = options.source.resolve(strict=True)
        self.original = self.source.read_bytes()
        self.lines = self.original.decode().splitlines(keepends=True)
        # Reproduce the active fingerprint with just the one owner-selected file.
        # Don't copy unrelated files, symlinks or the live database into a build.
        with tempfile.TemporaryDirectory() as work:
            source = Path(work) / self.source.name
            source.write_bytes(self.original)
            self.base = live.fingerprint(source)
        if self.source.suffix != ".rt" or live.fingerprint(self.source) != self.base:
            raise ValueError("use a standalone .rt source in its own directory")
        with live.closing_transaction(options.db) as db:
            db.execute("""CREATE TABLE IF NOT EXISTS editor_lines(
                session TEXT, base INTEGER, line INTEGER, editor TEXT, replacement TEXT,
                PRIMARY KEY(session,base,line))""")
            self.version, digest = self.active(db)
            if digest != self.base:
                raise ValueError("source differs from the active program")
            self.key = (options.session, self.version)

    def active(self, db):
        row = db.execute("SELECT id,digest FROM versions WHERE session=? ORDER BY id DESC LIMIT 1",
                         (self.options.session,)).fetchone()
        if not row:
            raise Conflict("no active version")
        return row

    def snapshot(self, db):
        if self.active(db) != (self.version, self.base):
            raise Conflict("active program changed, reopen on its source")
        return db.execute("SELECT line,editor,replacement FROM editor_lines "
                          "WHERE session=? AND base=? ORDER BY line", self.key).fetchall()

    def request(self, operation, cancelled, line=None, original=None, replacement=None):
        opts = self.options
        with live.closing_transaction(opts.db) as db:
            rows = self.snapshot(db)
            if operation == "claim":
                if line > len(self.lines) or self.lines[line - 1].rstrip("\r\n") != original:
                    raise Conflict(f"line {line} differs from the original")
                if replacement and replacement.splitlines() != [replacement]:
                    raise Conflict("replace one line without its newline")
                for number, editor, _ in rows:
                    if line == number and editor != opts.editor:
                        raise Conflict(f"conflict on line {line}, claimed by {editor}")
                db.execute("INSERT OR REPLACE INTO editor_lines VALUES (?,?,?,?,?)",
                           (*self.key, line, opts.editor, replacement))
            if operation == "undo":
                removed = db.execute("DELETE FROM editor_lines WHERE session=? AND base=? "
                                     "AND editor=? AND line=?", (*self.key, opts.editor, line))
                if not removed.rowcount:
                    raise Conflict(f"no claim of yours on line {line}")
            if operation in ("claim", "undo"):
                rows = self.snapshot(db)
            if cancelled.is_set():
                raise Conflict("cancelled")
        summary = dict(version=self.version, source=self.base, claims=[
            dict(line=n, editor=e) for n, e, _ in rows])
        if operation in ("watch", "claim", "undo"):
            return summary
        lines = list(self.lines)
        for number, _, text in rows:
            old = lines[number - 1]
            lines[number - 1] = text + old[len(old.rstrip("\r\n")):]
        if operation == "diff":
            return dict(summary, diff="".join(difflib.unified_diff(
                self.lines, lines, fromfile=self.source.name, tofile="draft/" + self.source.name)))
        if operation != "build" or not any(e == opts.editor for _, e, _ in rows):
            raise Conflict("claim a line before building")

        def check(db):
            # live.install runs this inside the staging transaction. A concurrent
            # edit, activation or cancellation rolls back both ticket and event.
            if cancelled.is_set() or self.snapshot(db) != rows:
                raise Conflict("cancelled or draft changed, review the diff again")

        with tempfile.TemporaryDirectory() as work:
            source = Path(work) / self.source.name
            source.write_bytes("".join(lines).encode())
            args = argparse.Namespace(**vars(opts), mode="build", llvm=False, image=None,
                                      cache=None, library=None, compiler=None, confine=True, within=check)
            args.source = source
            # The build progress line isn't a JSON-RPC response.
            with redirect_stdout(io.StringIO()):
                return live.build(args, live.fingerprint(source))
