#!/usr/bin/env python3
# SPDX-License-Identifier: Apache-2.0
"""Pack the committed preview sources for a second Mac with the same compiler kit."""
import argparse
import hashlib
from pathlib import Path
import subprocess
import sys
import tempfile

DEV = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(DEV))
import bundle
import driver_files


def inputs():
    live = bundle.live_stage
    files = {"LICENSE", "NOTICE", "macos/package/pack.py", "macos/package/install.py",
             *live.FILES, *driver_files.SOURCES}
    files.update("macos/package/dev/" + f for f in (
        "identity.py", "driver_files.py", "preflight.py", "rattle", "rattle-mac",
        "bundle.py", "preview.py", "preview_quick.py", "PREVIEW.md"))
    files.update("macos/package/dev/live/" + f for f in (
        *live.TOOLS, "app.py", "app.m", "stage.py", "README.md"))
    return sorted(files)


def pack(output, revision):
    git = ["git", "-C", str(bundle.REPO)]
    commit = subprocess.check_output(
        [*git, "rev-parse", "--verify", "--end-of-options", revision + "^{commit}"],
        text=True).strip()
    files = inputs()
    # The stage list comes from this checkout. Only archive matching committed inputs.
    subprocess.run([*git, "diff", "--exit-code", "--quiet", commit, "--", *files], check=True)
    subprocess.run([*git, "ls-files", "--error-unmatch", "--", *files],
                   stdout=subprocess.DEVNULL, check=True)
    with tempfile.TemporaryDirectory(dir=output.parent) as tmp:
        staged = Path(tmp) / "preview.tar.gz"
        subprocess.run([*git, "archive", "--format=tar.gz", "--prefix=rattle/",
                        "--output=" + str(staged), commit, "--", *files], check=True)
        data = staged.read_bytes()
        with output.open("xb") as dest:
            dest.write(data)
    print(commit, len(files), "files,", len(data), "bytes")
    print(hashlib.sha256(data).hexdigest(), output, sep="  ")


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("output", type=Path, help="new .tar.gz file outside the source tree")
    cli.add_argument("--revision", default="HEAD", help="commit with matching preview inputs")
    args = cli.parse_args()
    try:
        pack(args.output.resolve(), args.revision)
    except (OSError, subprocess.CalledProcessError) as error:
        cli.exit(1, f"Could not archive the preview. Check the revision and local edits. {error}\n")
