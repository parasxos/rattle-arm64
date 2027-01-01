#!/usr/bin/env python3
# SPDX-License-Identifier: Apache-2.0
"""Check Outputs.antt, Positional.antt and the Mac turns with the Mac kit. No launch or decoder.

The optional --plant asks for a write one byte past the entropy output and must fail.
--plant-position advances the pwrite cursor and must fail at effects.
"""
import argparse
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[6]


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--kit", required=True, type=Path)
    parser.add_argument("--plant", action="store_true")
    parser.add_argument("--plant-position", action="store_true")
    args = parser.parse_args()
    with tempfile.TemporaryDirectory() as work:
        work = Path(work)
        specs = work / "macrun/specs"
        (specs / "Lemmas").mkdir(parents=True)
        (work / "threads").mkdir()
        for name in ("Kernel.antt", "Buffers.antt", "Machine.antt"):
            shutil.copyfile(HERE.parent / "threads/src" / name, work / "threads" / name)

        # The launch needs the loader and linker. Keep the complete turns and
        # their imports, omitting only the launch and its own imports.
        trusted = (HERE / "specs/Trusted.antt").read_text()
        imports, rest = trusted.split("-- ## The launch", 1)
        turns = rest.split("-- ## The turns", 1)[1]
        imports = "\n".join(line for line in imports.splitlines()
                            if not line.startswith(("from Rattle.", "from RattleLemmas.", "from X86")))
        (specs / "Trusted.antt").write_text(imports + "\n-- ## The turns" + turns)
        (specs / "Lemmas.antt").write_text("pub mod Outputs\npub mod Positional\n")
        outputs = (HERE / "specs/Lemmas/Outputs.antt").read_text()
        if args.plant:
            outputs += """
pub past_output : is_some ((piece (getentropy 4096 2 0) [ 17, 91 ]).patch 4098) ≡ true
past_output = refl
"""
        (specs / "Lemmas/Outputs.antt").write_text(outputs)
        positional = (HERE / "specs/Lemmas/Positional.antt").read_text()
        if args.plant_position:
            marker = "result = record file {"
            if positional.count(marker) != 1:
                raise ValueError("could not locate write_to")
            positional = positional.replace(marker, marker + "\n  position = file.position + progress result;")
        (specs / "Lemmas/Positional.antt").write_text(positional)
        command = [sys.executable, "-B", ROOT / "arm64-evidence/wc/macho/check_antt.py",
                   "--kit", args.kit, f"macrun={specs.parent}"]
        for name in ("Behavior", "Instances", "Function", "Threads"):
            src = (work / "threads" if name == "Threads"
                   else ROOT / "rattle/compiler/backend/refinement" / name.lower() / "src")
            command += ["--on", f"Rattle{name}={src}", "--rename", f"Rattle{name}=Rattle{name}"]
        return subprocess.run(command).returncode


if __name__ == "__main__":
    sys.exit(main())
