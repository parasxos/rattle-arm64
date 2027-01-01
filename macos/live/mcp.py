#!/usr/bin/env python3
# SPDX-License-Identifier: Apache-2.0
"""Serve local Rattle observations and pre-staged trials over MCP stdio."""

import argparse
from concurrent.futures import ThreadPoolExecutor
import threading
import weakref
import json
from pathlib import Path
import re
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import live
import draft

VERSIONS = ("2025-11-25", "2025-06-18", "2025-03-26")
LIMIT = 65536
TOOLS = {
    "live_status": ("Inspect the active version without reading state.", {}, []),
    "live_pending": ("List this editor's staged proposals.", {}, []),
    "live_trace": ("Read up to 100 committed events visible to this editor.",
                   {"after": {"type": "integer", "minimum": 0, "maximum": 2**63 - 1}}, []),
    "live_trial": ("Compare a trusted proposal with the active version without saving results.",
                   {"ticket": {"type": "string", "pattern": "^[0-9a-f]{24}$"},
                    "action": {"type": "string", "pattern": "^[a-zA-Z0-9][a-zA-Z0-9_.-]{0,63}$"},
                    "words": {"type": "array", "items": {"type": "string", "maxLength": 256},
                              "maxItems": 32},
                    "migrated": {"type": "boolean"}}, ["ticket", "action"]),
}


LINE = {"type": "integer", "minimum": 1, "maximum": 2**31 - 1}
TEXT = {"type": "string", "maxLength": 8192}
EDIT = {
    "live_watch": ("Poll the source version and shared line claims.", {}, []),
    "live_claim": ("Replace an original line in the shared draft.",
                   {"line": LINE, "original": TEXT, "replacement": TEXT},
                   ["line", "original", "replacement"]),
    "live_diff": ("See the shared draft against the owner's source.", {}, []),
    "live_build": ("Stage the combined draft for the owner.", {}, []),
    "live_undo": ("Withdraw one of your line claims.", {"line": LINE}, ["line"]),
    "live_compare": ("Compare independent actions against the active program.",
                     {"ticket": TOOLS["live_trial"][1]["ticket"],
                      "actions": {"type": "array", "items": TOOLS["live_trial"][1]["action"],
                                  "minItems": 1, "maxItems": 16}}, ["ticket", "actions"]),
}


def valid(data, spec):
    kind = spec["type"]
    if kind == "boolean":
        return isinstance(data, bool)
    if kind == "integer":
        return type(data) is int and spec["minimum"] <= data <= spec["maximum"]
    if kind == "array":
        return (isinstance(data, list) and spec.get("minItems", 0) <= len(data) <= spec["maxItems"]
                and all(valid(item, spec["items"]) for item in data))
    if kind == "string" and isinstance(data, str) and "\x00" not in data:
        if "pattern" in spec:
            return re.fullmatch(spec["pattern"], data) is not None
        return len(data) <= spec["maxLength"]
    return False


def failure(number, code, message):
    return {"jsonrpc": "2.0", "id": number, "error": {"code": code, "message": message}}


class Service:
    def __init__(self, options):
        self.options = options
        self.phase = "new"

        self.draft = draft.Draft(options) if options.source else None
        self.tools = {**TOOLS, **EDIT} if self.draft else TOOLS

    def call(self, name, args, cancelled):
        # The owner fixes the context when starting this process. Client data
        # can never select another database, identity, executable or operation.
        def observe(mode, **params):
            if cancelled.is_set():
                raise draft.Conflict("cancelled")
            return live.editor_request(self.options.db, self.options.session, self.options.editor,
                                       mode, timeout=self.options.timeout, **params)

        try:
            if name == "live_compare":
                result = {"matches": {action: observe("trial", ticket=args["ticket"], action=action)["match"]
                                      for action in args["actions"]}}
            elif name in EDIT:
                result = self.draft.request(name[5:], cancelled, **args)
            else:
                result = observe(name[5:], **args)
        except draft.Conflict as exc:
            return {"isError": True, "content": [{"type": "text", "text": str(exc)}]}
        except live.ERRORS:
            return {"isError": True, "content": [{"type": "text", "text":
                    "Operation failed. Check this editor's proposals and the current version."}]}
        return {"isError": False, "content": [{"type": "text", "text": live.encode(result)}]}

    def handle(self, request, cancelled):
        if (not isinstance(request, dict) or request.get("jsonrpc") != "2.0"
                or not isinstance(request.get("method"), str)):
            return failure(None, -32600, "Invalid Request")
        method = request["method"]
        params = request.get("params", {})
        if "id" not in request:
            if (method == "notifications/initialized" and self.phase == "initializing"
                    and isinstance(params, dict)):
                self.phase = "ready"
            return None
        number = request["id"]
        if type(number) not in (str, int):
            return failure(None, -32600, "Invalid Request")
        if not isinstance(params, dict):
            return failure(number, -32602, "Invalid params")
        if method == "initialize":
            if self.phase != "new":
                return failure(number, -32600, "Already initialized")
            version = params.get("protocolVersion")
            if not isinstance(version, str):
                return failure(number, -32602, "Invalid protocolVersion")
            result = {"protocolVersion": version if version in VERSIONS else VERSIONS[0],
                      "capabilities": {"tools": {"listChanged": False}},
                      "serverInfo": {"name": "rattle-live", "version": "1.0"}}
            self.phase = "initializing"
        elif method == "ping":
            result = {}
        elif self.phase != "ready":
            return failure(number, -32002, "Initialize first")
        elif method == "tools/list":
            result = {"tools": [
                {"name": name, "description": about,
                 "inputSchema": {"type": "object", "properties": fields,
                                 "required": required, "additionalProperties": False}}
                for name, (about, fields, required) in self.tools.items()]}
        elif method == "tools/call":
            name, args = params.get("name"), params.get("arguments", {})
            if (not isinstance(name, str) or name not in self.tools or not isinstance(args, dict)
                    or params.keys() - {"name", "arguments", "_meta"}):
                return failure(number, -32602, "Invalid tool or arguments")
            _, fields, required = self.tools[name]
            if (args.keys() - fields.keys() or not set(required) <= args.keys()
                    or not all(valid(value, fields[key]) for key, value in args.items())):
                return failure(number, -32602, "Invalid arguments")
            result = self.call(name, args, cancelled)
        else:
            return failure(number, -32601, "Method not found")
        return {"jsonrpc": "2.0", "id": number, "result": result}


def invalid_number(_):
    raise ValueError("nonfinite JSON number")


def messages():
    source = sys.stdin.buffer
    while True:
        line = source.readline(LIMIT + 1)
        if not line:
            return
        if len(line) > LIMIT:
            while line and not line.endswith(b"\n"):
                line = source.readline(LIMIT + 1)
            reply = failure(None, -32600, "Request exceeds 64 KiB")
        else:
            try:
                request = json.loads(line.decode("utf-8"), parse_constant=invalid_number)
                yield request, None
                continue
            except (ValueError, RecursionError):
                reply = failure(None, -32700, "Parse error")
        yield None, reply


def serve(options):
    service = Service(options)
    pending = weakref.WeakValueDictionary()

    def respond(request, cancelled, reply):
        try:
            if reply is None and not cancelled.is_set():
                reply = service.handle(request, cancelled)
        except (ValueError, RecursionError):
            reply = failure(None, -32700, "Parse error")
        if reply is not None and not cancelled.is_set():
            print(live.encode(reply), flush=True)

    # Keep reading cancellation notifications while a build is in flight.
    # One worker preserves request order and owns stdout.
    with ThreadPoolExecutor(max_workers=1) as pool:
        for request, reply in messages():
            if (isinstance(request, dict) and request.get("jsonrpc") == "2.0"
                    and request.get("method") == "notifications/cancelled" and "id" not in request):
                params = request.get("params")
                number = params.get("requestId") if isinstance(params, dict) else None
                event = pending.get(number) if type(number) in (str, int) else None
                if event is not None:
                    event.set()
                continue
            cancelled = threading.Event()
            if isinstance(request, dict) and request.get("method") == "tools/call":
                number = request.get("id")
                if type(number) in (str, int):
                    pending[number] = cancelled
            pool.submit(respond, request, cancelled, reply)


def main(argv=None, prefix=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--db", type=Path, required=True, help="trusted live SQLite database")
    parser.add_argument("--session", type=live.identifier, default="main")
    parser.add_argument("--editor", type=live.identifier, required=True)
    parser.add_argument("--timeout", type=live.seconds, default=5, help="trial timeout in seconds")
    parser.add_argument("--source", type=Path, help="allow shared edits to a trusted standalone .rt")
    parser.add_argument("--build-timeout", type=live.seconds, default=600)
    if prefix is None:
        parser.add_argument("--native", type=Path, help="native installation for --source")
    else:
        parser.set_defaults(native=prefix)
    options = parser.parse_args(argv)
    if options.source and not options.native:
        parser.error("--source needs --native PREFIX")
    if not options.db.is_file():
        parser.error("use an existing trusted database")
    try:
        serve(options)
    except live.ERRORS as exc:
        parser.error(str(exc))


if __name__ == "__main__":
    main()
