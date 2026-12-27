#!/usr/bin/env python3
# SPDX-License-Identifier: Apache-2.0
"""Controls for the edit session check. A stand-in script takes the place of the compiler."""
import json
import os
from pathlib import Path
import shutil
import struct
import sys
import tempfile
import unittest
from unittest import mock

import sessions

# Its program is a script that holds the answers for the source that it was built from.
COMPILER = '''#!{python}
import json, os, pathlib, sys, time
fault = {fault!r}
answers = json.loads(pathlib.Path({expected!r}).read_text())
versions = json.loads(pathlib.Path({versions!r}).read_text())
output = pathlib.Path(sys.argv[sys.argv.index("--output") + 1])
source = next(arg for arg in sys.argv if arg.startswith("shapes=")).partition("=")[2].split(",")[0]
stays = "--incremental" in sys.argv or "--watch" in sys.argv
earlier = None

def build(text):
    global earlier
    state = next(name for name, it in versions.items() if text.endswith(it))
    aside = output.with_name("app.partial")
    if stays and output.exists() and fault != "old program stays":
        output.rename(aside)
    if answers[state] is None:
        print("error: mismatched types" + (" again" if stays and fault == "other message" else ""), file=sys.stderr)
        return fault == "false answer" and stays
    if stays and fault == "stale program" and state == "generic":
        state = "body"
    lines = dict(zip({seeds!r}, answers[state]["lines"]))
    aside.unlink(missing_ok=True)
    new = output.with_name("new")
    new.write_text("#!" + sys.executable + "\\nimport sys\\nfor line in sys.stdin:\\n"
                   f"    print({{lines!r}}[int(line)], flush=True)\\n")
    new.chmod(0o700)
    new.rename(output)
    return True

text = pathlib.Path(source).read_text()
good = build(text)
if not stays:
    sys.exit(not good)
while True:
    print("ok" if good else "failed", flush=True)
    if "--incremental" in sys.argv:
        if not sys.stdin.readline():
            break
    else:
        while pathlib.Path(source).read_text() == text:
            time.sleep(0.01)
    text = pathlib.Path(source).read_text()
    good = build(text)
if fault != "set aside for good":
    output.with_name("app.partial").unlink(missing_ok=True)
sys.exit(not good)
'''


class Controls(unittest.TestCase):
    def setUp(self):
        work = tempfile.TemporaryDirectory()
        self.addCleanup(work.cleanup)
        self.root = Path(work.name).resolve()

    def session(self, mode, fault=""):
        work = self.root / f"{mode} {fault}"
        work.mkdir()
        (work / "versions").write_text(json.dumps(sessions.versions()))
        compiler = work / "rattle"
        compiler.write_text(COMPILER.format(python=sys.executable, fault=fault, expected=str(sessions.EXPECTED),
                                            versions=str(work / "versions"), seeds=sessions.SEEDS))
        compiler.chmod(0o700)
        library = work / "library"
        for name in sessions.cross.LIBRARY:
            (library / name / "src").mkdir(parents=True)
            (library / name / "src/lib.rt").touch()
        project = sessions.Project(work / "sources")
        with mock.patch.object(sessions.platform, "system", return_value="stand-in"), \
                mock.patch.object(sessions, "compare_code", return_value={}):
            builder = sessions.Builder(compiler, library, work, 2)
            return sessions.session(builder, project, json.loads(sessions.EXPECTED.read_text()), "quick", mode)

    def test_a_right_session_passes(self):
        for mode in sessions.MODES:
            seen = self.session(mode)
            self.assertEqual(tuple(seen), (*sessions.STATES, "end"))
            self.assertEqual((seen["invalid"]["answer"], seen["invalid"]["left"]), ("failed", ["app.partial"]))
            self.assertEqual(seen["repair"]["still_running"], "revert")

    def test_a_wrong_session_is_noticed(self):
        for fault, reason in (("old program stays", "failed and left a program"),
                              ("stale program", "generic in incremental quick answers"),
                              ("other message", "said .* again"), ("false answer", "gave ok"),
                              ("set aside for good", "left .*app.partial")):
            with self.subTest(fault), self.assertRaisesRegex(ValueError, reason):
                self.session("incremental", fault)

    def test_edits(self):
        texts = sessions.versions()
        self.assertEqual(tuple(texts), sessions.STATES)
        self.assertEqual(texts["original"], texts["revert"])
        self.assertEqual(len(set(texts.values())), len(texts) - 1)

    @unittest.skipUnless(shutil.which("rustc"), "needs rustc")
    def test_expected_answers_are_rustcs(self):
        answers = sessions.reference(self.root)
        self.assertEqual(answers, json.loads(sessions.EXPECTED.read_text()))
        seen = [json.dumps(it) for state, it in answers.items() if state != "revert"]
        self.assertEqual(len(set(seen)), len(seen), "an edit has no effect")

    def test_a_process_that_says_nothing(self):
        read, write = os.pipe()
        with os.fdopen(read, "rb") as stream:
            lines = sessions.Lines(stream)
            os.write(write, b"ok\nhal")
            self.assertEqual(lines.next(), "ok")
            with self.assertRaisesRegex(ValueError, "in time"):
                lines.next(0.01)
            os.close(write)
            with self.assertRaisesRegex(ValueError, "ended before"):
                lines.next()

    def test_code_is_compared_without_addresses(self):
        def program(folder, gap, constant):
            """`caller` calls `callee`, forms an address, and adds a constant to something else."""
            code = {"caller": [0x94000000 | (12 + gap) // 4, 0x90000000 | gap << 5, 0x91000000 | gap << 10,
                               0x91000021 | constant << 10], "callee": [0xd65f03c0]}
            places = {"caller": (0x1000, 0), "callee": (0x1000 + 12 + gap, 16)}
            data = b"".join(struct.pack("<I", word) for words in code.values() for word in words)
            path = self.root / folder
            path.write_bytes(data)
            return path, [(name, va, len(code[name]) * 4, at) for name, (va, at) in places.items()]

        def compared(one, two):
            (ours, first), (theirs, second) = one, two
            with mock.patch.object(sessions.validate, "_functions", side_effect=[first, second]):
                return sessions.compare_code(ours, theirs)

        clean = program("clean", 4, 7)
        self.assertEqual(compared(program("moved", 64, 7), clean),
                         {"same": 2, "different": [], "only_clean": [], "only_session": []})
        self.assertEqual(compared(program("edited", 64, 8), clean)["different"], ["caller"])
        path, found = program("other", 64, 7)
        renamed = [(name.replace("callee", "other"), *rest) for name, *rest in found]
        self.assertEqual(compared((path, renamed), clean),
                         {"same": 0, "different": ["caller"], "only_clean": ["callee"], "only_session": ["other"]})


if __name__ == "__main__":
    unittest.main()
