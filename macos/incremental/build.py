#!/usr/bin/env python3
# SPDX-License-Identifier: Apache-2.0
"""Build a checked project, keeping one integer leaf's native object across edits."""
import argparse
import functools
import hashlib
import json
import os
from pathlib import Path
import re
import stat
import subprocess
import sys
import tempfile
import time

HERE = Path(__file__).resolve().parent
MIR = HERE.parent / "mir"
sys.path.insert(0, str(MIR))
import checked
from proof_cache import NotProved, digest, private

TARGET = "arm64-apple-macosx26.0"
FLAGS = ["--no-default-config", "-target", TARGET, "-O3", "-Wno-override-module"]
LEAF = [*FLAGS, "-c", "-x", "ir", "-", "-o", "leaf.o"]
ENV = {"PATH": "/usr/bin:/bin"}


def split(ir, name):
    """Recognize only llvm.mjs's plain integer definitions. Keep the exact body."""
    triple = f'target triple = "{TARGET}"\n'
    if not re.fullmatch(r"[a-zA-Z_][a-zA-Z_0-9]*(?:::[a-zA-Z_][a-zA-Z_0-9]*)+", name):
        raise ValueError("use a plain function path")
    if not ir.startswith(triple):
        raise ValueError("unexpected LLVM target")
    matches = list(re.finditer(
        rf'^define (i[0-9]+) (@"{re.escape(name)}#[0-9]+")\(([^\n()]*)\) \{{\n'
        r'([^}]*?)^\}\n', ir, re.MULTILINE))
    if len(matches) != 1:
        raise ValueError(f"{name}: expected one reachable integer function")
    match = matches[0]
    result, symbol, args, body = match.groups()
    if "@" in body or "!" in body or " asm " in body:
        raise ValueError(f"{name}: requires a self-contained leaf with no global references")
    params = args.split(", ") if args else []
    if not all(re.fullmatch(r"i[0-9]+ %p[0-9]+", arg) for arg in params):
        raise ValueError(f"{name}: only integer parameters are supported")
    types = ", ".join(arg.split()[0] for arg in params)
    declaration = f"declare {result} {symbol}({types})\n"
    return (triple + match.group()).encode(), ir[:match.start()] + declaration + ir[match.end():]


def lookup(path, key):
    # One record holds the key, SHA-256 and object. As for the crate cache,
    # corruption is detected but whoever controls the cache remains trusted.
    try:
        if not stat.S_ISREG(path.lstat().st_mode):
            raise ValueError(f"expected regular object record: {path}")
        data = path.read_bytes()
    except FileNotFoundError:
        return None
    if data[:32] == key and data[64:] and data[32:64] == hashlib.sha256(data[64:]).digest():
        return data[64:]
    return None


def xcrun(*args):
    return subprocess.check_output(["/usr/bin/xcrun", *args], text=True).strip()


@functools.lru_cache(maxsize=1)
def compiler_digest(clang, identity):
    # The toolchain is trusted and stable during a build. Rehash on replacement.
    return digest(clang)


def link(ir, name, cache, output, work):
    leaf, rest = split(ir, name)
    clang = Path(xcrun("--find", "clang")).resolve(strict=True)
    sdk = xcrun("--sdk", "macosx", "--show-sdk-path")
    start = time.perf_counter()
    # No headers or library inputs enter this compile. stdin, cwd-relative
    # output, fixed target, no clang config files or inherited build flags.
    info = clang.stat()
    identity = info.st_dev, info.st_ino, info.st_size, info.st_mtime_ns, info.st_ctime_ns
    compiler = compiler_digest(clang, identity)
    recipe = json.dumps([str(clang), compiler, LEAF, ENV], sort_keys=True).encode()
    key = hashlib.sha256(recipe + b"\0" + leaf).digest()
    cache.mkdir(mode=0o700, parents=True, exist_ok=True)
    private(cache)
    record = cache / f"{key.hex()}.object"
    saved = lookup(record, key)
    obj = work / "leaf.o"
    before_compile = time.perf_counter()
    if saved is not None:
        obj.write_bytes(saved)
    else:
        subprocess.run([clang, *LEAF], input=leaf, cwd=work, env=ENV, check=True)
    done = time.perf_counter()
    (work / "rest.ll").write_text(rest, encoding="utf-8")
    subprocess.run([clang, *FLAGS, "-isysroot", sdk, "rest.ll", "leaf.o", MIR / "runtime.c",
                    "-o", "app"], cwd=work, env=ENV, check=True)
    if saved is None:
        data = obj.read_bytes()
        with tempfile.TemporaryDirectory(dir=cache) as tmp:
            part = Path(tmp) / "record"
            part.write_bytes(key + hashlib.sha256(data).digest() + data)
            part.replace(record)
    # Use the same executable name for the linker's signature on every run.
    # Publish only a complete binary, and never replace an existing path.
    os.link(work / "app", output)
    return dict(function=name, reused=saved is not None, key=key.hex(), object=digest(obj),
                lookup_ms=1000 * (before_compile - start), object_ms=1000 * (done - before_compile))


def build(source, function, cache, output):
    start = time.perf_counter()
    source = source.resolve(strict=True)
    if os.path.lexists(output):
        raise ValueError(f"choose a new output: {output}")
    crates = checked.roots(source)
    crate = crates[-1][0]
    with tempfile.TemporaryDirectory() as tmp:
        mir = checked.verify(checked.KIT / "bin/rattle-host", checked.SHARE, crates,
                             Path(tmp).resolve(), projects=checked.project_files(crates),
                             cache=checked.directory(), jobs=1, reuse_only=True)
    print("MIR checked. LLVM and native code are outside the theorem.", file=sys.stderr)
    verified = time.perf_counter()
    with tempfile.TemporaryDirectory(dir=output.parent) as tmp:
        work = Path(tmp).resolve()
        path = work / "program.ll"
        subprocess.run(["node", MIR / "rattle-llvm.mjs", "--mir", crate, "--ir", path],
                       input=mir, check=True)
        result = link(path.read_text(encoding="utf-8"), f"{crate}::{function}", cache, output, work)
    result.update(check_s=verified - start, backend_s=time.perf_counter() - verified)
    return result


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("project", type=Path)
    parser.add_argument("--function", required=True)
    parser.add_argument("--cache", type=Path, required=True)
    parser.add_argument("-o", type=Path, required=True)
    parser.add_argument("--session", action="store_true",
                        help="after the first build, rebuild for each new output path on stdin")
    args = parser.parse_args()
    try:
        print(json.dumps(build(args.project, args.function, args.cache, args.o)), flush=True)
        if args.session:
            for line in sys.stdin:
                dest = Path(line.rstrip("\n"))
                print(json.dumps(build(args.project, args.function, args.cache, dest)), flush=True)
    except NotProved as error:
        sys.exit(f"missing proof record for {error}, use a kit with matching library proofs")
    except subprocess.CalledProcessError as error:
        sys.exit(f"build failed: {error.cmd[0]} {error.cmd[1]} exited {error.returncode}")
    except (OSError, ValueError) as error:
        sys.exit(f"build failed: {error}")
