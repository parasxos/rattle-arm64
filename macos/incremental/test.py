#!/usr/bin/env python3
# SPDX-License-Identifier: Apache-2.0
"""Exercise fresh verdicts, a private edit, invalidation and a false contract."""
import json
from pathlib import Path
import shutil
import statistics
import subprocess
import tempfile
import time
from unittest.mock import patch

import build


def check(path, expected):
    result = subprocess.run([path], capture_output=True)
    assert (result.returncode, result.stdout, result.stderr) == (expected, b"", b"")


def benchmark(root, ir, name, cache, reference):
    # Same lowered IR, warm compiler installation, alternating order. No proof
    # or lowering time enters these measurements. Use an empty cache per miss.
    times = {True: [], False: []}
    for i in range(6):
        for hit in (i % 2 == 0, i % 2 != 0):
            with tempfile.TemporaryDirectory(dir=root) as work:
                work = Path(work)
                app = work / "linked"
                before = time.perf_counter()
                row = build.link(ir, name, cache if hit else work / "empty", app, work)
                times[hit].append(round(1000 * (time.perf_counter() - before), 3))
                assert row["reused"] is hit
                assert app.read_bytes() == reference
    cold, warm = map(statistics.median, [times[False], times[True]])
    print(json.dumps(dict(link_ms=times, empty_ms=cold, hit_ms=warm, saved_ms=cold - warm)))


def test(root):
    project = root / "example"
    shutil.copytree(build.HERE / "example", project)
    source = project / "main.rt"
    cache = root / "store"

    def run(label, store=cache):
        output = root / label
        row = build.build(project / "app.crates", "apply_mask", store, output)
        print(label, json.dumps(row), flush=True)
        return row

    first = run("first")
    assert not first["reused"]
    check(root / "first", 44)
    source.write_text(source.read_text().replace("x ^ 1", "x ^ 2"))
    with patch.object(build, "link", wraps=build.link) as linked:
        edit = run("edit")
        ir, name = linked.call_args.args[:2]
    assert edit["reused"] and edit["key"] == first["key"]
    assert edit["object"] == first["object"]
    check(root / "edit", 47)
    clean = run("clean", root / "empty")
    assert not clean["reused"] and clean["object"] == edit["object"]
    reference = (root / "clean").read_bytes()
    assert reference == (root / "edit").read_bytes()
    print("byte-identical private edit", build.digest(root / "clean"), flush=True)
    benchmark(root, ir, name, cache, reference)

    # Move an assumption outside the leaf, keeping its source unchanged.
    source.write_text(source.read_text().replace("MASK: u8 = 12", "MASK: u8 = 13"))
    changed = run("changed")
    assert not changed["reused"] and changed["key"] != first["key"]
    assert changed["object"] != first["object"]
    check(root / "changed", 46)
    run("changed-clean", root / "empty2")
    assert (root / "changed").read_bytes() == (root / "changed-clean").read_bytes()

    source.write_text(source.read_text().replace("fn main() -> u8", "fn main() -> u8 ensures { result ≡ 0 }"))
    with patch.object(build, "link", side_effect=AssertionError("codegen before verdict")):
        try:
            run("wrong")
        except subprocess.CalledProcessError as error:
            assert error.cmd[1] == "theorem"
        else:
            raise AssertionError("false contract accepted")
    assert not (root / "wrong").exists()

    record = cache / f'{edit["key"]}.object'
    record.write_bytes(record.read_bytes()[:-1])
    assert build.lookup(record, bytes.fromhex(edit["key"])) is None
    try:
        build.split(ir, "sample::main")
    except ValueError as error:
        assert "global references" in str(error)
    else:
        raise AssertionError("non-leaf accepted")
    print("PASS changed assumption, false contract, corruption and non-leaf")


if __name__ == "__main__":
    with tempfile.TemporaryDirectory() as tmp:
        test(Path(tmp))
