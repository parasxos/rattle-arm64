#!/usr/bin/env python3
# SPDX-License-Identifier: Apache-2.0
"""Render small pictures with the ray tracer demo, and compare them with those of an independent build."""
import argparse
import ctypes
import hashlib
import json
from pathlib import Path
import platform
import struct
import subprocess
import sys
import tempfile
import time

PICTURES = Path(__file__).with_name("pictures.json")
SMALL = (("fast", "town", 16, 9), ("fast", "stairs", 16, 9), ("plain", "stairs", 16, 9),
         ("fast", "town", 64, 36), ("fast", "stairs", 64, 36))
# The plain renderer tries all 6,251 shapes for each ray. The desk has 5.2 million, and takes 1 GB.
LARGE = (("plain", "town", 16, 9), ("fast", "desk", 16, 9))
ROUNDS = 5       # for each small picture, as threads may run in another order each time
WIDE = 64 * 36   # pixels enough that several threads are seen at once
WAIT = 900       # seconds for one picture


def count_threads(pid):
    """How many threads a process has now, or 0 if it has ended."""
    if platform.system() == "Linux":
        try:
            return len(list(Path(f"/proc/{pid}/task").iterdir()))
        except OSError:
            return 0
    # proc_taskinfo in sys/proc_info.h: six 64-bit numbers, then twelve of 32 bits.
    info = ctypes.create_string_buffer(96)
    size = ctypes.CDLL(None).proc_pidinfo(pid, 4, ctypes.c_uint64(0), info, 96)
    return struct.unpack("<6Q12i", info.raw)[15] if size == 96 else 0


def render(program, case, wait=WAIT):
    """The picture's bytes, and the most threads seen at once."""
    kind, scene, width, height = case
    name = f"{kind} {scene} {width}x{height}"
    with tempfile.TemporaryFile() as out, tempfile.TemporaryFile() as errors:
        child = subprocess.Popen([program, kind, scene, str(width), str(height)],
                                 stdin=subprocess.DEVNULL, stdout=out, stderr=errors)
        most, end = 0, time.monotonic() + wait
        try:
            while child.poll() is None:
                if time.monotonic() > end:
                    raise ValueError(f"{name}: no picture in {wait} seconds")
                most = max(most, count_threads(child.pid))
                time.sleep(0.0002)
        finally:
            child.kill()
            child.wait()
        out.seek(0)
        errors.seek(0)
        picture, said = out.read(), errors.read()
    if child.returncode or said:
        raise ValueError(f"{name}: exit status {child.returncode}, {said[:500]!r}")
    header = f"P6 {width} {height} 255\n".encode()
    if not picture.startswith(header):
        raise ValueError(f"{name}: wrong header {picture[:20]!r}")
    if len(picture) != len(header) + 3 * width * height:
        raise ValueError(f"{name}: {len(picture) - len(header)} bytes of pixels, not {3 * width * height}")
    return name, picture, most


def check(program, wanted, cases=SMALL, rounds=ROUNDS, wait=WAIT):
    """Compare each picture with the wanted digest. Without any, only require that the rounds agree."""
    found = {}
    for case in cases:
        kind, _, width, height = case
        digests, most = set(), 0
        for _ in range(rounds):
            name, picture, seen = render(program, case, wait)
            digests.add(hashlib.sha256(picture).hexdigest())
            most = max(most, seen)
        if len(digests) != 1:
            raise ValueError(f"{name}: {len(digests)} different pictures in {rounds} rounds")
        if wanted is not None and digests != {wanted[name]}:
            raise ValueError(f"{name}: other pixels than the independent build's")
        if kind == "plain" and most > 1:
            raise ValueError(f"{name}: {most} threads, and the plain renderer starts none")
        # One waits, so a third says that two render at once.
        if kind == "fast" and width * height >= WIDE and most < 3:
            raise ValueError(f"{name}: never more than {most} threads at once")
        found[name] = {"bytes": len(picture), "sha256": digests.pop(), "rounds": rounds, "most_threads": most}
        print(f"PASS {name}, {width * height} pixels, up to {most} threads at once", file=sys.stderr, flush=True)
    return found


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("program", type=Path, help="the demo")
    parser.add_argument("--large", action="store_true", help="also two slow pictures, one of which takes 1 GB")
    parser.add_argument("--record", action="store_true", help="write new pictures.json from a trusted independent build")
    args = parser.parse_args()
    try:
        program = args.program.resolve(strict=True)
        wanted = None if args.record else json.loads(PICTURES.read_text())["pictures"]
        found = check(program, wanted)
        if args.large or args.record:
            found.update(check(program, wanted, LARGE, 1))
        if args.record:
            pictures = {name: it["sha256"] for name, it in found.items()}
            PICTURES.write_text(json.dumps({"pictures": pictures}, indent=2) + "\n")
    except (ValueError, KeyError, OSError) as error:
        parser.exit(1, f"ray tracer check: {error}\n")
    print(json.dumps(found, indent=2))


if __name__ == "__main__":
    main()
