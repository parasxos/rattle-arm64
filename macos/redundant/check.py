#!/usr/bin/env python3
# SPDX-License-Identifier: Apache-2.0
"""Prove and run the installed sample. Require rejection of a wrong outlier."""
import argparse
import os
from pathlib import Path
import shutil
import subprocess
import tempfile


def check(prefix, work):
    driver = prefix / "bin/rattle-mac"
    library = prefix / "share/rattle/macos/redundant"
    env = dict(os.environ, RATTLE_PROOF_CACHE=str(work / "cache"))
    output = work / "demo"
    subprocess.run([driver, library / "demo.crates", "--prove", "-o", output],
                   cwd=work, env=env, check=True)
    subprocess.run([output], cwd=work, check=True)
    print("PASS installed sample checked and exited with 0", flush=True)

    changed = work / "changed"
    shutil.copytree(library, changed)
    source = changed / "src/lib.rt"
    text = source.read_text()
    old = "Vote::Majority(b, Outlier::First, a)"
    if text.count(old) != 1:
        raise ValueError("expected one branch with the first answer as outlier")
    source.write_text(text.replace(old, "Vote::Majority(b, Outlier::Second, a)"))
    result = subprocess.run([driver, changed / "lib.crates", "--prove", "--library"],
                            cwd=work, env=env, text=True, capture_output=True)
    if result.returncode != 1 or not all(part in result.stderr for part in
                                         ("`compare_three`", "goal returns", "specs.vote")):
        raise ValueError("expected refusal of the wrong outlier\n" + result.stderr)
    print("PASS wrong outlier refused at compare_three's return contract")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("prefix", type=Path)
    args = parser.parse_args()
    with tempfile.TemporaryDirectory() as folder:
        check(args.prefix.resolve(strict=True), Path(folder).resolve())
