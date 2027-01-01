#!/usr/bin/env python3
# SPDX-License-Identifier: Apache-2.0
"""Check the Mac reader's entry and text theorems with an installed Apple Silicon kit."""
import argparse
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile

from install import ROOT, native, rejected

COMPILER = ROOT / "rattle/compiler"
WRITER = COMPILER / "backend/aarch64/macos/writer/specs"
PREFIX = "Rattle-macho_writer-specs."
ROOTS = [PREFIX + name for name in (
    "MacFileEntry.entry_at", "MacFileEntry.text_at", "MacFileEntry.linked_at",
    "MacFileCases.intended",
    "MacFileCases.displaced", "MacFileCases.truncated")]


def elaborate(kit, work, extra_crates=(), extra_modules=()):
    """The kit supplies the logic. Mount the reader and its compiler dependencies as specs."""
    refinement = COMPILER / "backend/refinement"
    crates = {name: refinement / name.lower() / "src"
              for name in ("Behavior", "Instances", "Function")}
    crates.update(Lists=work / "lists", Lemmas=work / "lemmas")
    specs = work / "specs"
    for folder, source, modules in (
        (specs, WRITER, "MachO MacFile MacFileLoads MacFileEntry MacFileCases"),
        (crates["Lists"], COMPILER / "base/lists/src", "Cases Elements"),
        (crates["Lemmas"], COMPILER / "lemmas/src",
         "Digits Integers Lists Quantifiers Widths Proofs/Lists/Appending"),
    ):
        for name in modules.split():
            path = folder / (name + ".antt")
            path.parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(source / (name + ".antt"), path)
    (crates["Lemmas"] / "Proofs.antt").write_text("pub mod Lists\n")
    (crates["Lemmas"] / "Proofs/Lists.antt").write_text("pub mod Appending\n")
    for path in extra_modules:
        shutil.copyfile(path, specs / path.name)
    command = [sys.executable, "-B", ROOT / "arm64-evidence/wc/macho/check_antt.py",
               "--kit", kit, "--keep", f"macho_writer={specs}"]
    for name, folder in crates.items():
        command += ["--on", f"Rattle{name}={folder}", "--rename", f"Rattle{name}=Rattle{name}"]
    for name, folder in extra_crates:
        command += ["--on", f"{name}={folder}", "--rename", f"{name}={name}"]
    subprocess.run(command, env={**os.environ, "TMPDIR": str(work)}, check=True)
    out, = work.glob("check_antt.*/out")
    return out


def modules(out, target, roots=ROOTS):
    """Copy the whole modules reachable from the roots, including indirect name lookups."""
    target.mkdir()
    files = {path.stem: path for folder in [out / "checked", *out.glob("*.contracts.cache")]
             for path in folder.glob("*.oantt")}
    todo = {name.rsplit(".", 1)[0] for name in roots}
    while todo:
        path = files[todo.pop()]
        if (target / path.name).exists():
            continue
        shutil.copyfile(path, target / path.name)
        with path.open("rb") as source:
            for line in source:
                if line.startswith(b"--@ interface "):
                    break
                if line.startswith((b"--@ import ", b"--@ saw ")):
                    todo.add(line.split()[2].decode())


def check(kit, work):
    checker = kit / "bin/antt-core"
    native(checker)
    folder = work / "modules"
    modules(elaborate(kit, work), folder)
    command = [checker, "--kernel", "new", "--allow-native-ext", "nat,char,string", "-j", "3"]
    trial = work / "trial.core.antt"
    for entry, size in ((1024, 48), (1028, 48), (1024, 44)):
        trial.write_text(
            f'"Entry.trial" : "{PREFIX}MacFileCases.Trial" (\\nat {entry}) (\\nat {size})\n'
            f'"Entry.trial" = "{PREFIX}MacFileCases.original"\n')
        positive = (entry, size) == (1024, 48)
        names = ["Entry.trial"] + (ROOTS if positive else [])
        show = [arg for name in names for arg in ("--show", name)]
        run = subprocess.run([*command, *show, folder, trial], capture_output=True, text=True)
        if positive:
            lines = run.stdout.splitlines()
            if (run.returncode or not lines or lines[-1] != "passed"
                    or sum(line.endswith("; axioms: none") for line in lines) != len(names)):
                raise ValueError(f"reader proofs failed\n{run.stdout[-800:]}\n{run.stderr[-800:]}")
            print("passed without axioms:", ", ".join(names))
        else:
            reason = rejected(run.returncode, run.stdout + run.stderr, "Entry.trial")
            print(f"refused Entry.trial with entry {entry}, text size {size} ({reason})")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--kit", required=True, type=Path)
    args = parser.parse_args()
    with tempfile.TemporaryDirectory() as work:
        check(args.kit.resolve(strict=True), Path(work).resolve())
