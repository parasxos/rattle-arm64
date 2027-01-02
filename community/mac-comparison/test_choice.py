#!/usr/bin/env python3
# SPDX-License-Identifier: Apache-2.0
"""Check trial eligibility before either compiler gets a turn."""
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

import choice
from freeze import digest


class Choice(unittest.TestCase):
    def setUp(self):
        work = tempfile.TemporaryDirectory()
        self.addCleanup(work.cleanup)
        root = Path(work.name).resolve()
        self.ours = root / "arm kit/bin/rattle-mac"
        self.mpe = root / "mpe/bin/rattle-mac"
        lib = self.ours.parents[1] / "libexec"
        for launcher in (self.ours, self.mpe):
            launcher.parent.mkdir(parents=True)
            launcher.write_text("#!/bin/sh\nexit 1\n")
            launcher.chmod(0o755)
        self.mpe.with_name("rattle").write_bytes(b"peer")
        (lib / "bin").mkdir(parents=True)
        self.source = lib / "SOURCE"
        self.source.write_text("original")
        files = {"bin/rattle-host": "host", "bin/rattle-mac": "driver"}
        for name, value in files.items():
            (lib / name).write_text(value)
        pins = dict(source="original", installed={n: digest(lib / n) for n in files})
        record = root / "mac-reproduction/0.4.2-delivery.json"
        record.parent.mkdir()
        record.write_text(json.dumps(pins))
        trial = root / "comparison"
        trial.mkdir()
        for p in (patch.object(choice, "HERE", trial),
                  patch.object(choice, "MPE_COMPILER", digest(self.mpe.with_name("rattle"))),
                  patch.object(choice, "verify", return_value={"ours": {"source": "original"}})):
            p.start()
            self.addCleanup(p.stop)

    def test_identify_the_bad_launcher_before_either_build(self):
        alias = self.mpe.with_name("alias")
        alias.symlink_to(self.ours)
        missing = self.ours.with_name("missing")
        cases = [
            (missing, self.mpe, "--arm64 does not point to a file"),
            (self.ours, Path(""), "--mpe needs the absolute path"),
            (self.ours, alias, "same launcher"),
            (self.ours, self.mpe, "--mpe needs the MPE launcher"),
        ]
        self.mpe.with_name("rattle").unlink()
        with patch.object(choice, "trial") as build:
            for ours, mpe, reason in cases:
                with self.subTest(reason=reason), self.assertRaisesRegex(ValueError, reason) as err:
                    choice.run("mpe", ours, mpe)
                self.assertNotIn(str(self.ours.parents[2]), str(err.exception))
            self.mpe.chmod(0o644)
            with self.assertRaisesRegex(ValueError, "--mpe is not executable"):
                choice.run("arm64", self.ours, self.mpe)
            build.assert_not_called()

    def test_wrong_version_stops_before_either_build(self):
        self.source.write_text("newer")
        with patch.object(choice, "trial") as build:
            for first in ("arm64", "mpe"):
                with self.assertRaisesRegex(ValueError, "0.4.2"):
                    choice.run(first, self.ours, self.mpe)
            build.assert_not_called()

    def test_relocated_homebrew_script(self):
        lib = self.ours.parents[1] / "libexec"
        script = f'#!/bin/bash\nPATH="{lib}/tools:$PATH" exec "{lib}/bin/rattle-mac"  "$@"\n'
        self.ours.write_text(script)
        choice.check(self.ours, self.mpe)
        self.ours.write_text(script.replace(str(lib), "/old/libexec"))
        with self.assertRaisesRegex(ValueError, "outside this kit"):
            choice.check(self.ours, self.mpe)


if __name__ == "__main__":
    unittest.main()
