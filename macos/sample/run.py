#!/usr/bin/env python3
# SPDX-License-Identifier: Apache-2.0
"""Run the two named originals, a file test and two Darwin variants against a Mac kit."""
import csv
from hashlib import sha256
import os
from pathlib import Path
import platform
import subprocess
import sys
import tempfile

HERE = Path(__file__).resolve().parent
LIB = HERE.parents[1] / "rattle/tests/library"
MODES = {"baseline": [], "quick": ["--quick"]}


def edit(data, old, new):
    if data.count(old) != 1:
        raise ValueError(f"expected exactly one {old!r}")
    return data.replace(old, new)


def cases():
    net = LIB / "net/options.rt"
    tree = LIB / "paths/tree.rt"
    traits = LIB / "traits/extend_impls.rs"
    with (HERE / "sample.tsv").open() as records:
        frozen = {row["source"]: row for row in csv.DictReader(records, delimiter="\t")}
    for path in (net, tree, traits):
        row = frozen[str(path.relative_to(LIB.parents[1]))]
        fixture = path.with_suffix(".output" if path == tree else ".stdout")
        if (row["source_sha256"] != sha256(path.read_bytes()).hexdigest() or
                row["expected_stdout_sha256"] != sha256(fixture.read_bytes()).hexdigest()):
            raise ValueError(f"{path}: source or output fixture changed")
    output = net.with_suffix(".stdout").read_bytes()
    mac = edit(output, b"[2]\ntrue\ntrue false\ntrue\n", b"false\n")
    yield traits, "original", traits.read_bytes(), 0, traits.with_suffix(".stdout").read_bytes()
    yield net, "original", net.read_bytes(), 0, mac
    yield tree, "original", tree.read_bytes(), 1, b""
    yield net, "darwin", edit(net.read_bytes(), b"group_v4().is_ok()",
                              b"group_v4().unwrap_err().raw_os_error() == Some(99)"), 0, edit(
                                  output, b"[2]\ntrue\ntrue false\ntrue\n", b"true\n")
    yield tree, "darwin", edit(tree.read_bytes(), br'b"\xff"', b'b"z"'), 0, edit(
        tree.with_suffix(".output").read_bytes(), br'a/\xFF', b'a/z')


def check(kit, work):
    print(platform.machine(), platform.mac_ver()[0], "kit", (kit / "SOURCE").read_text().strip(),
          "host", sha256((kit / "bin/rattle-host").read_bytes()).hexdigest())
    subprocess.run(["xcrun", "clang", "-Wall", "-Wextra", "-Werror", HERE / "control.c", "-o", work / "control"],
                   check=True, timeout=60)
    native = subprocess.run([work / "control"], cwd=work, check=True, capture_output=True, timeout=10)
    print(native.stdout.decode(), end="")
    print("mode\tcase\tsource\texit\tstdout_sha256\tsource_sha256", flush=True)
    env = {**os.environ, "PATH": f"{kit}/tools:{os.environ['PATH']}"}
    for mode, flags in MODES.items():
        for path, kind, data, status, output in cases():
            folder = work / f"{mode}-{kind}-{path.stem}"
            scratch = folder / "scratch"
            scratch.mkdir(parents=True)
            source = folder / path.name
            source.write_bytes(data)
            if path.suffix == ".rs":
                source = folder / "project.crates"
                source.write_text("extend_impls extend_impls.rs std\n")
            binary = folder / "program"
            subprocess.run([kit / "bin/rattle-mac", source, "-o", binary, "--unproved", *flags],
                           cwd=folder, check=True, timeout=180, env=env)
            result = subprocess.run([binary, scratch], cwd=folder, capture_output=True, timeout=15)
            print(mode, path.relative_to(LIB), kind, result.returncode, sha256(result.stdout).hexdigest(),
                  sha256(data).hexdigest(), sep="\t", flush=True)
            if (result.returncode, result.stdout) != (status, output) or (status and b"code: 84," not in result.stderr):
                raise SystemExit(f"{mode} {path} {kind}: {result.stdout!r} {result.stderr!r}")


if __name__ == "__main__":
    if len(sys.argv) != 2:
        sys.exit("usage: run.py KIT")
    with tempfile.TemporaryDirectory(prefix="rattle-sample-") as work:
        check(Path(sys.argv[1]).resolve(), Path(work).resolve())
