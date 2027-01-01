#!/usr/bin/env python3
# SPDX-License-Identifier: Apache-2.0
"""Compare the entire installed 0.4.2 payload with the seven cached archives."""
import argparse
import hashlib
import io
import json
from pathlib import Path, PurePosixPath
import shutil
import sys
import tarfile
import tempfile
import zlib

sys.path.insert(0, str(Path(__file__).resolve().parent))
from delivery import COMMIT, RECORD, digest, require

PROOFS = PurePosixPath("share/rattle/proofs/v1")
CHUNK = 1 << 20


def cached(cache, name, pin):
    for path in [cache / name, *cache.glob("*--" + name)]:
        if path.is_file() and digest(path) == pin:
            return path
    raise ValueError(f"Missing or changed archive: {name}")


def content(stream, packed=False):
    """Hash decoded bytes, including exactly one complete zlib stream if packed."""
    h = hashlib.sha256()
    decoder = zlib.decompressobj() if packed else None
    size = 0
    while block := stream.read(CHUNK):
        if decoder:
            while block:
                data = decoder.decompress(block, CHUNK)
                require(not decoder.unused_data, "Trailing bytes in proof stream")
                size += len(data)
                h.update(data)
                block = decoder.unconsumed_tail
        else:
            size += len(block)
            h.update(block)
    if decoder:
        require(decoder.eof, "Truncated proof stream")
    return size, h.hexdigest()


def inventory(prefix):
    files = set()
    for path in prefix.rglob("*"):
        rel = path.relative_to(prefix).as_posix()
        if path.is_symlink():
            require(rel in ("tools/bash", "tools/python3"), f"Unexpected link: {rel}")
        elif not path.is_dir():
            require(path.is_file(), f"Unexpected file type: {rel}")
            files.add(rel)
    return files


def verify(prefix, cache):
    record = json.loads(RECORD.read_text())
    require(record["source"] == COMMIT, "Unexpected release record")
    archives = {name: cached(cache, name, pin) for name, pin in record["resources"].items()}
    require(len(archives) == 7, "Expected seven formula resources")
    files = inventory(prefix)
    matches = {}

    def compare(path, stream, packed=False):
        name = path.as_posix()
        require(name in files, f"Missing or repeated file: {name}")
        files.remove(name)
        expected = content(stream)
        with (prefix / name).open("rb") as installed:
            require(content(installed, packed) == expected, f"Changed file: {name}")
        matches[name] = expected

    def scan(stream, group):
        total = 0
        with tarfile.open(fileobj=stream, mode="r|*", bufsize=CHUNK) as archive:
            for entry in archive:
                if entry.isdir():
                    continue
                require(entry.isfile(), f"Unexpected archive entry: {entry.name}")
                path = PurePosixPath(entry.name)
                packed = False
                src = archive.extractfile(entry)
                if group == "proofs":
                    path.relative_to(PROOFS)
                    if path == PROOFS / "kit.json":
                        src = io.BytesIO(json.dumps(json.load(src), sort_keys=True).encode())
                    elif path.name != "record.json":
                        path = path.with_name(path.name + ".z")
                        packed = True
                else:
                    path = path.relative_to("rattle")
                    if group == "host" and path.as_posix() == "SHA256SUMS":
                        path = PurePosixPath("HOST.sha256")
                    if group == "driver":
                        path = PurePosixPath("share/rattle/host") / path
                compare(path, src, packed)
                total += 1
        print(group, total, flush=True)

    for name in ("tahoe", "driver"):
        with archives[f"rattle-{name}-0.4.2.tar.gz"].open("rb") as stream:
            scan(stream, name)
    with tempfile.TemporaryFile() as joined:
        for part in "abcd":
            with archives[f"rattle-host-0.4.2.tar.xz.{part}"].open("rb") as stream:
                shutil.copyfileobj(stream, joined)
        joined.seek(0)
        scan(joined, "host")
    proofs = "rattle-proofs-0.4.2.tar.xz"
    line = f"{record['resources'][proofs]}  {proofs}\n"
    compare(PROOFS.parent.with_suffix(".sha256"), io.BytesIO(line.encode()))
    with archives[proofs].open("rb") as stream:
        scan(stream, "proofs")
    require(not files, f"Extra files: {sorted(files)[:4]}")
    return matches


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("prefix", type=Path, help="installed 0.4.2 libexec")
    cli.add_argument("--cache", type=Path, default=Path.home() / "Library/Caches/Homebrew/downloads")
    args = cli.parse_args()
    try:
        table = verify(args.prefix, args.cache)
        data = json.dumps(table, sort_keys=True, separators=(",", ":")).encode()
        print(len(table), "installed files matched, logical inventory", hashlib.sha256(data).hexdigest())
    except (OSError, KeyError, ValueError, tarfile.TarError, zlib.error) as error:
        raise SystemExit(f"installed: {error}")

