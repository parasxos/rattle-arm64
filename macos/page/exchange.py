#!/usr/bin/env python3
# SPDX-License-Identifier: Apache-2.0
"""Export a staged page change or rebuild and preview a trusted one offline."""
import argparse
from contextlib import redirect_stdout
import json
from pathlib import Path
import secrets
import sys
import tempfile

sys.dont_write_bytecode = True
import change  # noqa: E402
from change import compose, live, serve  # noqa: E402

FORMAT = "rattle-page-change/1"
MIGRATION = {"apply": "candidate.migrate", "undo": "base.migrate"}
FIELDS = {"format", "source", "base", "candidate", "migration", "edits"}


def export(app, ticket, path):
    """Only take the texts pinned by the ticket, never the editor's current files."""
    proposal, writes = change.proposal(app, ticket)
    package = dict(format=FORMAT, source=app.source.name, base=proposal.source,
                   candidate=proposal.candidate, migration=MIGRATION,
                   edits={name: text for name, _, text, _ in writes})
    with path.open("x", encoding="utf-8") as output:
        json.dump(package, output, indent=2, sort_keys=True, ensure_ascii=False)
        output.write("\n")
    return dict(base=proposal.source, candidate=proposal.candidate, files=sorted(package["edits"]))


def unique(pairs):
    result = dict(pairs)
    if len(result) != len(pairs):
        raise ValueError("duplicate field in change package")
    return result


def preview(app, path):
    """Check both fingerprints before the compiler or either migration can run."""
    package = json.loads(path.read_text(encoding="utf-8"), object_pairs_hook=unique)
    if (not isinstance(package, dict) or set(package) != FIELDS or package["format"] != FORMAT
            or package["migration"] != MIGRATION or not isinstance(package["edits"], dict)
            or not package["edits"]):
        raise ValueError("unsupported change package")
    base, candidate = package["base"], package["candidate"]

    def check_base():
        active = app.database_rows("SELECT digest FROM versions WHERE session='main' "
                                   "ORDER BY id DESC LIMIT 1")
        if (package["source"] != app.source.name or active != [(base,)]
                or live.fingerprint(app.source) != base):
            raise ValueError("wrong base for this change")

    def stage(args, binary, digest):
        check_base()  # A save during the build also stops us before migration.
        return live.install(args, binary, digest)

    check_base()
    tree = change.sources(app, base)
    for name, text in package["edits"].items():
        # Package paths can only select existing, validated local sources.
        if (name not in tree or name.endswith(".antt") or not isinstance(text, str)
                or text == tree[name] or "\x00" in text):
            raise ValueError(f"invalid source edit: {name}")
        tree[name] = text
    with tempfile.TemporaryDirectory(prefix="rattle-import-") as work:
        source = Path(work) / app.source.name
        compose.write(source.parent, tree)
        if live.fingerprint(source) != candidate or candidate == base:
            raise ValueError("candidate fingerprint mismatch")
        # Give each preview a fresh editor so no other proposal is replaced.
        args = app.arguments("build", source=source, editor="offline." + secrets.token_hex(12),
                             confine=True, within=lambda db: app.record(db, candidate, tree))
        ticket = live.build(args, candidate, stage)["ticket"]
    try:
        return change.preview(app, ticket)
    except live.ERRORS:
        app.editors.reject(ticket)
        raise


def main(native=None):
    parser = argparse.ArgumentParser(prog="rattle-live exchange" if native else None, description=__doc__)
    if native is None:
        parser.add_argument("--native", required=True, help="compiler prefix as for change.py")
    else:
        parser.set_defaults(native=str(native))
    parser.add_argument("--db", type=Path)
    parser.add_argument("source", type=Path)
    parser.add_argument("operation", choices=("export", "preview"))
    parser.add_argument("package", type=Path)
    parser.add_argument("--ticket", help="local editor ticket to export")
    args = parser.parse_args()
    if (args.operation == "export") != bool(args.ticket):
        parser.error("supply --ticket for export only")
    try:
        database = args.db or args.source.parent / ".rattle-live.sqlite"
        if not database.is_file():
            raise ValueError("missing page database")
        if args.source.suffix not in (".rt", ".crates"):
            raise ValueError("expected a .rt or .crates page")
        app = serve.App(args.source, database, args.native, confine=True)
        if app.problem:
            raise ValueError(app.problem)
        with redirect_stdout(sys.stderr):  # Keep build progress out of the JSON result.
            if args.operation == "export":
                result = export(app, args.ticket, args.package)
            else:
                result = preview(app, args.package)
        print(live.encode(result))
    except live.ERRORS as error:
        print(str(error), file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
