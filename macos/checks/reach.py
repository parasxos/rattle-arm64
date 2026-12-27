#!/usr/bin/env python3
# SPDX-License-Identifier: Apache-2.0
"""Follow the far jumps of real Rattle functions in signed Mac programs.

  python3 -B macos/checks/reach.py KIT/bin/rattle-host -O3 [SIZE...]

The generated program has an `if` and a `while` that jump over a body of
SIZE statements. Each build lists the jumps that span over 30000 bytes in
the linked code and compares the output with values computed here. Without
sizes it searches for the first body that a single conditional branch no
longer spans. Every build compiles the library again. Allow some minutes.
"""
import argparse
from pathlib import Path
import random
import struct
import subprocess
import sys
import tempfile
import time

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent))
import cross
import macho

LIMIT, WORD, SEED = 1 << 20, (1 << 64) - 1, 12345
FORMS = (("b", 0xfc000000, 0x14000000, 0, 26), ("b.cond", 0xff000010, 0x54000000, 5, 19),
         ("cbz", 0x7e000000, 0x34000000, 5, 19), ("tbz", 0x7e000000, 0x36000000, 5, 14))


def constants(size):
    rng = random.Random(7)
    return [(rng.getrandbits(64), rng.getrandbits(64) | 1) for _ in range(size)]


def source(size):
    body = "\n".join(f"        a = (a ^ {c:#x}).wrapping_mul({d:#x});" for c, d in constants(size))
    return f"""#![dialect(Rust)]
fn ahead(start: u64, skip: bool) -> u64 {{
    let mut a = start;
    if !skip {{
{body}
    }}
    a
}}
fn back(start: u64, count: u64) -> u64 {{
    let mut a = start;
    let mut i = 0u64;
    while i < count {{
{body}
        i += 1;
    }}
    a
}}
fn main() {{
    let seed = std::env::args().nth(1).unwrap().parse::<u64>().unwrap();
    println!("{{}} {{}} {{}} {{}}", ahead(seed, false), ahead(seed, true), back(seed, 0), back(seed, 3));
}}
"""


def expected(size):
    values, rounds = constants(size), []
    a = SEED
    for _ in range(3):
        for c, d in values:
            a = (a ^ c) * d & WORD
        rounds.append(a)
    return f"{rounds[0]} {SEED} {SEED} {rounds[2]}\n"


def far_jumps(program):
    """Name, offset and distance of each jump over 30000 bytes in the guest's code."""
    files = {}
    macho.layout(program, 2, file_ranges=files)
    offset, size = files["__RTEXT"]
    with program.open("rb") as f:
        f.seek(offset)
        code = f.read(size)
    found = []
    for at, (word,) in enumerate(struct.iter_unpack("<I", code)):
        for name, mask, fixed, low, width in FORMS:
            if word & mask == fixed:
                words = word >> low & (1 << width) - 1
                distance = 4 * (words - (words >> width - 1 << width))
                if abs(distance) > 30000 and 0 <= 4*at + distance < size:
                    found.append((name, 4*at, distance))
    return found


def check(args, size, work):
    """Whether a single conditional branch still spans the body, from a checked run."""
    program, image = work / f"reach{size}", work / "image.s"
    file = work / "reach.rt"
    file.write_text(source(size))
    image.unlink(missing_ok=True)
    start = time.monotonic()
    subprocess.run(cross.command(args, file, work), check=True, stdin=subprocess.DEVNULL)
    subprocess.run(["/bin/sh", cross.LINK, image, program], check=True, stdin=subprocess.DEVNULL)
    seconds = time.monotonic() - start
    run = subprocess.run([program, str(SEED)], capture_output=True, text=True, timeout=60)
    jumps = far_jumps(program)
    program.unlink()
    print(f"{size} statements in {seconds:.0f} s:",
          ", ".join(f"{name} {distance:+} at {at:#x}" for name, at, distance in jumps), flush=True)
    if (run.returncode, run.stdout) != (0, expected(size)):
        raise ValueError(f"{size}: status {run.returncode}, {run.stdout!r} for {expected(size)!r}")
    return [abs(distance) for name, _, distance in jumps if name != "b"]


def search(test):
    near = 1500
    spans = test(near)
    if not spans:
        print("no single conditional branch at this size")
        return test(near * 20)
    # The span grows with the body, so this is about where the reach ends.
    far = near * LIMIT // max(spans)
    for size in (far * 49//50, far * 51//50):
        if not test(size):
            far = size
            break
        near = size
    else:
        raise ValueError("a single conditional branch at every size")
    while far - near > 1:
        middle = (near + far) // 2
        if test(middle):
            near = middle
        else:
            far = middle
    print(f"a single conditional branch up to {near} statements")


def main():
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False,
                                     formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("compiler", type=Path, help="hosted Rattle compiler for this Mac")
    parser.add_argument("sizes", type=int, nargs="*", metavar="SIZE")
    parser.add_argument("--library", type=Path, help="matching library sources")
    group = parser.add_mutually_exclusive_group()
    for flag in ("--baseline", "--quick", "-O3"):
        group.add_argument(flag, dest="mode", action="store_const", const=flag)
    args = parser.parse_args()
    args.compiler, args.image = str(args.compiler.resolve(strict=True)), None
    with tempfile.TemporaryDirectory(prefix="rattle reach ") as tmp:
        work = Path(tmp).resolve()
        try:
            if args.sizes:
                for size in args.sizes:
                    check(args, size, work)
            else:
                search(lambda size: check(args, size, work))
        except (OSError, ValueError, subprocess.SubprocessError) as error:
            parser.exit(1, f"reach: {error}\n")


if __name__ == "__main__":
    main()
