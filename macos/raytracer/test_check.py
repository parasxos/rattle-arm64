#!/usr/bin/env python3
# SPDX-License-Identifier: Apache-2.0
"""Run the check on substitute programs, good and bad. No Rattle compiler is needed.

Set RATTLE_RAYTRACER_RUSTC to a rustc to also build the reference and check its small pictures.
"""
import contextlib
import hashlib
import io
import json
import os
from pathlib import Path
import sys
import tempfile
import unittest

import check
import demo
import reference

# FAULT is replaced by a line that spoils one program.
PROGRAM = """#!{python} -IS
import os, sys, threading, time
kind, scene, width, height = sys.argv[1], sys.argv[2], int(sys.argv[3]), int(sys.argv[4])
header = b"P6 %d %d 255\\n" % (width, height)
pixels = bytes(i * len(scene) % 251 for i in range(3 * width * height))
workers = 4 if kind == "fast" else 0
FAULT
threads = [threading.Thread(target=time.sleep, args=(0.5,)) for _ in range(workers)]
for it in threads: it.start()
for it in threads: it.join()
sys.stdout.buffer.write(header + pixels)
"""
CASES = (("plain", "stairs", 4, 3), ("fast", "stairs", 64, 36))
FAULTS = {
    "wrong header": 'header = b"P6 %d %d 255\\n" % (height, width)',
    "bytes of pixels, not": "pixels = pixels[:-1]",
    "37 bytes of pixels, not 36": 'pixels += b"\\n"',
    "other pixels": "pixels = pixels[:-1] + bytes([pixels[-1] ^ 1])",
    "different pictures": "pixels = os.urandom(len(pixels))",
    "never more than 2 threads": "workers = min(workers, 1)",
    "5 threads, and the plain": "workers = 4",
    "exit status 3": "sys.stdout.buffer.write(header + pixels); sys.stdout.flush(); os._exit(3)",
    "exit status 0, b'late": 'print("late", file=sys.stderr)',
    "no picture in": "time.sleep(60)",
}


def digests(cases):
    found = {}
    for kind, scene, width, height in cases:
        pixels = bytes(i * len(scene) % 251 for i in range(3 * width * height))
        picture = b"P6 %d %d 255\n" % (width, height) + pixels
        found[f"{kind} {scene} {width}x{height}"] = hashlib.sha256(picture).hexdigest()
    return found


class SourceTests(unittest.TestCase):
    def test_crates_come_from_bazel(self):
        found = demo.crates()
        self.assertEqual(len(found), 21)
        self.assertEqual(found["machine"][0], "examples/ray_tracer/avx2/machine")
        self.assertCountEqual(found["demo"][1], ["core", "fast", "optics", "ordinary", "plain", "scenes", "std"])
        for name, deps in demo.cross.LIBRARY.items():
            self.assertCountEqual(found[name][1], deps, name)
        seen = set()
        for name, (_, deps, _) in found.items():
            self.assertLessEqual(set(deps), seen, name)
            seen.add(name)

    def test_options_come_from_bazel(self):
        words = demo.command("rattle", "out", 4)
        self.assertEqual(words[words.index("demo") + 1:words.index("--output")],
                         ["-O3", "--whole-program", "--no-fallback"])
        self.assertEqual(demo.options({"o3": True}), ["-O3"])
        for unknown in ({"o3": True, "stack_size": 1}, {"processor": "x86-64-v4"}):
            with self.assertRaisesRegex(ValueError, "no known option"):
                demo.options(unknown)

    def test_every_picture_has_a_digest(self):
        names = [f"{kind} {scene} {width}x{height}" for kind, scene, width, height in check.SMALL + check.LARGE]
        self.assertEqual(list(json.loads(check.PICTURES.read_text())["pictures"]), names)


class CheckTests(unittest.TestCase):
    def run_check(self, fault, rounds=2, wait=20):
        with tempfile.TemporaryDirectory() as tmp, contextlib.redirect_stderr(io.StringIO()):
            program = Path(tmp) / "demo"
            program.write_text(PROGRAM.replace("{python}", sys.executable).replace("FAULT", fault))
            program.chmod(0o755)
            return check.check(program, digests(CASES), CASES, rounds, wait)

    def test_good_program_passes(self):
        found = self.run_check("")
        self.assertEqual([it["bytes"] for it in found.values()], [47, 6925])
        self.assertEqual(found["fast stairs 64x36"]["most_threads"], 5)

    def test_every_fault_is_found(self):
        for message, fault in FAULTS.items():
            with self.subTest(message), self.assertRaisesRegex(ValueError, message):
                self.run_check(fault, wait=1 if "sleep" in fault else 20)


@unittest.skipUnless(os.environ.get("RATTLE_RAYTRACER_RUSTC"), "needs RATTLE_RAYTRACER_RUSTC")
class ReferenceTests(unittest.TestCase):
    def test_small_pictures(self):
        with tempfile.TemporaryDirectory() as tmp, contextlib.redirect_stderr(io.StringIO()):
            program = Path(tmp) / "demo"
            reference.build(program, os.environ["RATTLE_RAYTRACER_RUSTC"])
            check.check(program, json.loads(check.PICTURES.read_text())["pictures"], rounds=2)


if __name__ == "__main__":
    unittest.main()
