#!/usr/bin/env python3
# SPDX-License-Identifier: Apache-2.0
"""Package a repeated host build with the already rebuilt 0.4.2 base on this Mac."""
import argparse
import json
from pathlib import Path
import runpy
import shutil
import subprocess
import sys
from types import SimpleNamespace

sys.path.insert(0, str(Path(__file__).resolve().parent))
from check import COMMIT, RECIPE, check_inputs, digest, expected, require


def repack(src, inputs, original, host, dest):
    """Run the release's packaging steps on trusted local build products."""
    def git(*args):
        return subprocess.check_output(["git", "-C", src, *args], text=True).strip()

    manifest = expected()
    require(git("rev-parse", "HEAD") == COMMIT and not git("status", "--porcelain"),
            "Use the clean 0.4.2 checkout from the initial build")
    require(digest(src / RECIPE) == manifest["sha256"][RECIPE], "Release recipe changed")
    require((original / "commit").read_text().strip() == COMMIT, "Different initial build")
    provenance = json.loads((original / "base/provenance.json").read_text())
    require(provenance["compiler_commit"] == COMMIT, "Different base")
    check_inputs(inputs, manifest["recipe_inputs_sha256"])
    recipe = runpy.run_path(str(src / RECIPE))
    args = SimpleNamespace(out=dest, version="0.4.2", jobs=4, **{
        name: (inputs / name).resolve(strict=True)
        for name in ("kit", "bundle", "antt", "vendor", "notices")
    })
    steps = recipe["steps"](args, COMMIT)
    wanted = {"07-host-archive", "08-parts", "09-driver-archive", "11-base-archive",
              "12-git-init", "13-git-add", "14-git-commit", "15-formula",
              "16-install", "17-one-source", "20-tests"}
    selected = [s for s in steps if s[0] in wanted]
    require(len(selected) == len(wanted), "Missing release step")
    dest.mkdir()
    stage = dest / "stage"
    shutil.copytree(host, stage)
    # The repeated stage supplies its own bin/ and share/rattle/host. The
    # library and logic trees come from the original release input step.
    for path in (original / "stage/share/rattle").iterdir():
        if path.name != "host":
            copy = shutil.copytree if path.is_dir() else shutil.copy2
            copy(path, stage / "share/rattle" / path.name)
    shutil.copytree(original / "base", dest / "base", symlinks=True)
    recipe["run"](selected, dest / "log")
    print(f"Installed the repeated host under {dest / 'prefix'} with the original rebuilt base")


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("src", type=Path, help="trusted clean release checkout")
    cli.add_argument("inputs", type=Path, help="parent of the five pinned input directories")
    cli.add_argument("original", type=Path, help="output of build_release.py")
    cli.add_argument("host", type=Path, help="output of host/compile.py --fixed-workdir")
    cli.add_argument("dest", type=Path, help="new directory outside the inputs and checkout")
    a = cli.parse_args()
    try:
        paths = [p.resolve(strict=True) for p in (a.src, a.inputs, a.original, a.host)]
        require(all(not a.dest.resolve().is_relative_to(p) for p in paths),
                "Choose a destination outside the build inputs and checkout")
        repack(*paths, a.dest.absolute())
    except (OSError, ValueError, subprocess.CalledProcessError) as error:
        cli.exit(1, f"Could not assemble the comparison kit. {error}\n")
