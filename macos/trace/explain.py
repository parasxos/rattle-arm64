#!/usr/bin/env python3
# SPDX-License-Identifier: Apache-2.0
"""Inspect a live value against the preceding build and try a different operator.

  python3 -IB macos/trace/explain.py --native PREFIX --demo
  python3 -IB macos/trace/explain.py --native PREFIX PROJECT/app.crates
"""
import argparse
from contextlib import ExitStack
import json
from pathlib import Path
import re
import shutil
import sys
import tempfile
import threading
import time

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent / "page"))
import serve  # noqa: E402
from serve import live  # noqa: E402
from sources import masked  # noqa: E402

METHODS = ("saturating_add", "saturating_sub", "saturating_mul", "wrapping_div")
SITE = re.compile(r"observed!\(\w+, \w+, (\w+), \w+\)")


def operations(stderr, texts):
    """Match the numbered observations to the exact built source. Keep u64s as strings for JS."""
    lines = stderr.decode().splitlines()
    if len(lines) < 2 or lines[-1] != f"end\t{len(lines)-1}":
        raise ValueError("no complete operation trace for this action")
    result, files = [], {}
    for order, line in enumerate(lines[:-1], 1):
        kind, number, path, row, col, left, right, value = line.split("\t")
        row, col = int(row), int(col)
        if (kind != "op" or number != str(order) or path not in texts or
                any(not re.fullmatch("[0-9]{1,20}", x) or int(x) >= 2**64 for x in (left, right, value))):
            raise ValueError("invalid operation trace")
        if path not in files:
            files[path] = masked(texts[path]).splitlines()
        code = files[path]
        site = SITE.match(code[row - 1], col - 1) if 1 <= row <= len(code) and col > 0 else None
        if not site or site[1] not in METHODS:
            raise ValueError("unmapped operation")
        result.append(dict(file=path, line=row, column=col, end=site.end() + 1,
                           method=site[1], expression=site[0], left=left, right=right, result=value))
    return result


def signatures(ops):
    return [(op["method"], op["left"], op["right"], op["result"]) for op in ops]


def replay(code, texts, before, action, index):
    """Replay the actual action, including its stderr probes. Never stage or activate it."""
    live.sandbox.probe()
    with tempfile.TemporaryDirectory() as work:
        binary = Path(work).resolve() / "app"
        binary.write_bytes(code)
        binary.chmod(0o500)
        run = live.run("replay", live.sandbox.invocation(str(binary), [action]),
                       (before + "\n").encode(), 5, cwd="/", env={})
    if run.status:
        raise ValueError("replay failed")
    state = live.encode(json.loads(run.stdout))
    ops = operations(run.stderr, texts)
    elements = json.loads(live.transition(code, state, ["view"], 5, True))["elements"]
    if type(index) is not int or not 0 <= index < len(elements):
        raise ValueError("missing value")
    item = elements[index]
    if (item["kind"] != "text" or "private" in item or
            item["text"].split()[-1:] != [ops[-1]["result"]]):
        raise ValueError("select the public result of the marked calculation")
    return state, ops, item["text"]


def candidate(app, texts, digest, op, method):
    """Change one method token in a fresh copy. The build callback returns bytes only."""
    if method not in METHODS:
        raise ValueError("unknown operator")
    with tempfile.TemporaryDirectory() as work:
        root = Path(work).resolve()
        for name, text in texts.items():
            if Path(name).is_absolute() or ".." in Path(name).parts:
                raise ValueError("invalid source path")
            target = root / name
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_text(text, encoding="utf-8")
        source = root / app.source.name
        if live.fingerprint(source) != digest:
            raise ValueError("incomplete source snapshot")
        changed = texts.copy()
        path = op["file"]
        lines = texts[path].splitlines(keepends=True)
        row = op["line"] - 1
        match = SITE.match(lines[row], op["column"] - 1)
        if not match or match[0] != op["expression"]:
            raise ValueError("ambiguous source span")
        lines[row] = lines[row][:match.start(1)] + method + lines[row][match.end(1):]
        changed[path] = "".join(lines)
        (root / path).write_text(changed[path], encoding="utf-8")
        args = app.arguments("build", source=source)
        code = live.build(args, live.fingerprint(source), lambda _, binary, __: live.read_executable(binary))
        return code, changed


def receipt(version, previous, step, ordinal, op, method, match):
    """The entire export format. No input, operands, source text, paths, actions or outputs."""
    return dict(schema="rattle.operation.v1", version=version, previous=previous, step=step,
                ordinal=ordinal, line=op["line"], column=op["column"], end=op["end"],
                operator=op["method"], trial=method, matched=match)


class Inspector(serve.App):
    export = None

    def last_step(self):
        rows = self.database_rows("SELECT id,action FROM journal ORDER BY id DESC LIMIT 1")
        return rows[0][0] if rows and rows[0][1] != "migrate" else None

    def snapshot(self):
        step = self.last_step()
        data = super().snapshot()
        if step and self.last_step() == step:
            for item in data["view"]["elements"]:
                if (item["kind"] == "text" and "private" not in item and
                        re.search(r"(?:^|\s)[0-9]{1,20}$", item["text"])):
                    item["step"] = step
        return data

    def explain(self, step, index, method=None):
        with self.writing() as db:
            rows = db.execute("SELECT id,digest,program,state FROM versions WHERE session='main' "
                              "ORDER BY id DESC LIMIT 2").fetchall()
            last = db.execute("SELECT id,version,action,before,after FROM journal ORDER BY id DESC LIMIT 1").fetchone()
            if len(rows) < 2 or not last or last[2] == "migrate":
                raise ValueError("build two revisions and click an action first")
            (version, digest, code, state), (previous, old_digest, old, _) = rows
            if type(step) is not int or (step, version, state) != (last[0], last[1], last[4]):
                raise ValueError("the page changed, select the value again")

            def sources(key):
                return dict(db.execute("SELECT path,text FROM sources WHERE digest=?", (key,)))

            texts, reference = sources(digest), sources(old_digest)
        action, before = last[2:4]
        after, current, label = replay(code, texts, before, action, index)
        expected, prior, other = replay(old, reference, before, action, index)
        if state != after:
            raise ValueError("replay disagrees with the live journal")
        if current[-1]["result"] == prior[-1]["result"]:
            raise ValueError("that value agrees with the previous build")
        first = next((i for i, pair in enumerate(zip(signatures(current), signatures(prior)))
                      if pair[0] != pair[1]), None)
        if first is None:
            raise ValueError("no paired operation explains the difference")
        op = current[first]
        result = dict(ordinal=first + 1, current=op, previous=prior[first], methods=METHODS,
                      label=label, reference=other, version=version, priorVersion=previous)
        if method is not None:
            trial, edited = candidate(self, texts, digest, op, method)
            output, tested, display = replay(trial, edited, before, action, index)
            match = output == expected and signatures(tested) == signatures(prior) and display == other
            result.update(display=display, matched=match)
        with self.lock:
            if self.last_step() != step or self.current() != (version, state, code):
                raise ValueError("the page changed, select the value again")
            if method is not None and self.export:
                record = receipt(version, previous, step, first + 1, op, method, match)
                print(live.encode(record), file=self.export, flush=True)
        return result


class Handler(serve.Handler):
    def route(self, body):
        if (self.command, self.path) == ("GET", "/"):
            page = (serve.HERE / "page.html").read_text() + (HERE / "explain.html").read_text()
            return self.reply(200, page, "text/html")
        if (self.command, self.path) == ("POST", "/api/explain"):
            return self.reply(200, self.server.app.explain(body["step"], body["index"], body.get("method")))
        return super().route(body)


def demo(work, native):
    """Seed the unmodified page widgets with a good award and then a broken one."""
    root = work / "game"
    for name in ("app.crates", "main.rt", "widgets/lib.rt", "page/lib.rt"):
        (root / name).parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(serve.HERE / "demo" / name, root / name)
    manifest, main = root / "app.crates", root / "main.rt"
    manifest.write_text(manifest.read_text().replace("app main.rt", "award award.rt std\napp main.rt")
                        .rstrip() + " award\n")
    main.write_text(main.read_text().replace("count.saturating_add(STEP)", "award::award(count, STEP)"))
    award = root / "award.rt"
    shutil.copyfile(HERE / award.name, award)
    app = Inspector(manifest, work / "live.sqlite", native, confine=True)
    digest, texts = live.fingerprint(manifest), app.sources()
    live.build(app.arguments("build", within=lambda db: app.record(db, digest, texts)), digest)
    award.write_text(award.read_text().replace("saturating_mul", "saturating_add"))
    return app


def start(app):
    server = serve.Server(app)
    server.RequestHandlerClass = Handler
    threading.Thread(target=app.watch, daemon=True).start()
    threading.Thread(target=server.serve_forever, daemon=True).start()
    return server


def main(native=None):
    intro = __doc__.splitlines()[0] if native else __doc__
    parser = argparse.ArgumentParser(prog="rattle-trace explain" if native else None,
                                     description=intro, formatter_class=argparse.RawDescriptionHelpFormatter)
    if native is None:
        parser.add_argument("--native", required=True, help="installed kit prefix")
    else:
        parser.set_defaults(native=str(native))
    parser.add_argument("--save", type=Path, help="new file for redacted trial records")
    group = parser.add_mutually_exclusive_group(required=True)
    group.add_argument("--demo", action="store_true", help="use a temporary live counter")
    group.add_argument("project", nargs="?", type=Path, help="watch a trusted instrumented live project")
    args = parser.parse_args()
    with ExitStack() as stack:
        export = stack.enter_context(args.save.open("x")) if args.save else None
        work = Path(stack.enter_context(tempfile.TemporaryDirectory())).resolve()
        app = (demo(work, args.native) if args.demo else
               Inspector(args.project.resolve(strict=True), work / "live.sqlite", args.native, confine=True))
        app.export = export
        server = start(app)
        stack.callback(serve.stop, server)
        try:
            # Never offer the healthy version as the live side of the demo.
            while args.demo and app.current_version() == 1:
                if app.problem:
                    parser.error(app.problem)
                time.sleep(0.1)
            print(server.url, flush=True)
            while True:
                time.sleep(3600)
        except KeyboardInterrupt:
            return 0


if __name__ == "__main__":
    sys.exit(main())
