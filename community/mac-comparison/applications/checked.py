#!/usr/bin/env python3
# SPDX-License-Identifier: Apache-2.0
"""Build a benchmark with the installed Mac driver and its normal proof settings."""
import argparse
import hashlib
import json
from pathlib import Path
import shutil
import subprocess
import time

import trial


def stage(folder, app):
    source = trial.stage(folder, app)
    if app == "compress":
        roots = {n: trial.codec.root(n).parent.parent for n in trial.codec.needed(app)}
    elif app == "demo":
        roots = {n: trial.demo.ROOT / path for n, (path, _, _) in trial.demo.crates().items()
                 if not path.startswith("library/")}
    else:
        roots = {}
    # Application source hashes in the timing table cover .rt, .rs and .crates.
    # The checked driver also needs each crate's sibling proof directories.
    for name, root in roots.items():
        for part in ("specs", "proofs", "lemmas"):
            if (root / part).is_dir():
                shutil.copytree(root / part, folder / name / part)
    return source


def proof_inputs(folder):
    digest = hashlib.sha256()
    for path in sorted(folder.rglob("*.antt")):
        digest.update(f"{path.relative_to(folder)} {trial.digest(path)}\n".encode())
    return digest.hexdigest()


def measure(app, folder):
    fixture = json.loads((trial.HERE / "results-20270101.json").read_text())
    row, = [r for r in fixture["results"] if r["app"] == app and r["route"] == "baseline"]
    driver = shutil.which("rattle-mac")
    if driver is None:
        raise ValueError("the 0.4.2 Homebrew driver must be on PATH")
    root = Path(driver).resolve().parents[1]
    if (root / "libexec/SOURCE").read_text().strip() != fixture["machine"]["versions"]["ours"]["source"]:
        raise ValueError("the installed release differs from the original timing table")
    folder.mkdir()
    source = stage(folder, app)
    proofs = proof_inputs(folder)
    if source != row["source_sha256"]:
        raise ValueError("the application inputs differ from the original timing table")
    start = time.monotonic()
    with (folder / "compile.log").open("wb") as stream:
        result = subprocess.run([driver, "app.crates", "-o", "app"], cwd=folder,
                                stdin=subprocess.DEVNULL, stdout=stream, stderr=subprocess.STDOUT)
    elapsed = time.monotonic() - start
    verdict = "Program MIR checked. No Mac process theorem covers the executable."
    lines = (folder / "compile.log").read_text().splitlines()
    if result.returncode or verdict not in lines:
        raise ValueError(f"no checked program, see {folder / 'compile.log'}")
    if proof_inputs(folder) != proofs or trial.sources(folder) != source:
        raise ValueError("inputs changed during compilation")
    target = folder / "app"
    subprocess.run(["codesign", "--verify", "--strict", target], check=True)
    run = trial.execute(folder, app)
    if run["outcome"] != "matched" or any(run[key] != row["run"][key]
                                           for key in ("answer_sha256", "stdin_sha256", "arguments")):
        raise ValueError("input or decoded answer changed")
    report = dict(app=app, source_sha256=source, specs_sha256=proofs,
                  compiler_seconds=round(elapsed, 3), executable_sha256=trial.digest(target),
                  bytes=target.stat().st_size, run=run, verdict=verdict,
                  reused=next((line for line in lines if line.startswith("Proof cache reused ")), None))
    (folder / "checked.json").write_text(json.dumps(report, indent=2) + "\n")
    print(app, report["bytes"], "bytes", run["wall_ns"] / 1e6, "ms")


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("app", choices=trial.ARGS)
    cli.add_argument("output", type=Path, help="a new directory")
    args = cli.parse_args()
    measure(args.app, args.output.resolve())
