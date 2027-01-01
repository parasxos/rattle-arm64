#!/usr/bin/env python3
# SPDX-License-Identifier: Apache-2.0
"""Drive two editors over installed stdio and require an owner decision."""
import json
from pathlib import Path
import subprocess
import sys
import tempfile


def test(prefix, root):
    live = prefix / "bin/rattle-live"
    project = root / "counter"

    def run(*args, messages=None):
        data = "".join(json.dumps(m) + "\n" for m in messages or ())
        result = subprocess.run([live, *args], input=data, capture_output=True, text=True,
                                cwd=project if project.exists() else root, timeout=180)
        if result.returncode:
            raise RuntimeError(result.stdout + result.stderr)
        return [json.loads(row) for row in result.stdout.splitlines()]

    def owner(*args):
        return run(*args)[-1]

    def exchange(editor, *messages):
        init = {"jsonrpc": "2.0", "id": 1, "method": "initialize",
                "params": {"protocolVersion": "2025-06-18"}}
        ready = {"jsonrpc": "2.0", "method": "notifications/initialized"}
        return run("mcp", "--editor", editor, "--db", ".rattle-live.sqlite",
                   "--source", "main.rt", messages=[init, ready, *messages])[1:]

    def call(name, **args):
        return {"jsonrpc": "2.0", "id": 2, "method": "tools/call",
                "params": {"name": "live_" + name, "arguments": args}}

    def edit(editor, name, **args):
        result = exchange(editor, call(name, **args))[0]["result"]
        text = result["content"][0]["text"]
        if result["isError"]:
            raise ValueError(text)
        return json.loads(text)

    owner("new", "counter")
    source = project / "main.rt"
    original = source.read_text()
    owner("--confine", "build", "--native", str(prefix), "main.rt")
    before = owner("status", "--show-state")
    award = "const AWARD: u64 = 10;"
    reset = '        "reset" => 0,'
    a = original.splitlines().index(award) + 1
    b = original.splitlines().index(reset) + 1
    edit("alice", "claim", line=a, original=award, replacement=award.replace("10", "7"))
    edit("bob", "claim", line=b, original=reset, replacement=reset.replace("0", "3"))
    assert len(edit("alice", "watch")["claims"]) == 2
    diff = edit("bob", "diff")["diff"]
    assert "+const AWARD: u64 = 7;" in diff and '"reset" => 3,' in diff
    conflict = exchange("bob", call("claim", line=a, original=award, replacement=""))[0]["result"]
    assert conflict["isError"] and f"conflict on line {a}" in conflict["content"][0]["text"]
    assert exchange("bob", call("undo", line=a))[0]["result"]["isError"]
    print("PASS disjoint edits, same-line conflict and foreign undo refusal", flush=True)

    cancel = {"jsonrpc": "2.0", "method": "notifications/cancelled", "params": {"requestId": 2}}
    ping = {"jsonrpc": "2.0", "id": 3, "method": "ping"}
    replies = exchange("alice", call("build"), cancel, ping)
    assert [r["id"] for r in replies] == [3] and not owner("pending")["proposals"]
    ticket = edit("alice", "build")["ticket"]
    assert not edit("alice", "trial", ticket=ticket, action="win")["match"]
    assert edit("alice", "compare", ticket=ticket, actions=["reset", "lose"])["matches"] == {
        "reset": False, "lose": True}
    assert exchange("alice", call("approve", ticket=ticket))[0]["error"]["code"] == -32602
    assert len(edit("bob", "undo", line=b)["claims"]) == 1
    assert owner("status", "--show-state") == before and source.read_text() == original
    print("PASS cancelled build, reconnect, staging, trial, comparison and local undo", flush=True)

    owner("approve", ticket)
    for action, expected in (("win", 7), ("reset", 3)):
        owner("send", action)
        assert owner("status", "--show-state")["state"] == expected
    assert owner("undo")["version"] == before["version"]
    print("PASS owner alone activates both staged changes and rolls back")


if __name__ == "__main__":
    with tempfile.TemporaryDirectory() as work:
        test(Path(sys.argv[1]).resolve(strict=True), Path(work))
