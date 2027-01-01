#!/usr/bin/env python3
# SPDX-License-Identifier: Apache-2.0
"""Check Mac trace lemmas with the Mac kit. No launcher or instruction decoder.

The optional --plant asks for a write one byte past the entropy output and must fail.
--plant-position advances the pwrite cursor and must fail at effects.
--plant-sendto claims an invalid destination length, result or retry and must fail.
--plant-openat supplies a creation mode to a read-only open and must fail.
--plant-receive shifts the source-length input by one byte and must fail.
--plant-command grants a setter write access and must fail at malformed_setter.
"""
import argparse
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[6]


def main(argv=None, *, observation=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--kit", required=True, type=Path)
    parser.add_argument("--plant", action="store_true")
    parser.add_argument("--plant-position", action="store_true")
    parser.add_argument("--plant-sendto", choices=("length", "result", "retry"))
    parser.add_argument("--plant-command", action="store_true")
    parser.add_argument("--plant-openat", action="store_true")
    parser.add_argument("--plant-receive", action="store_true")
    args = parser.parse_args(argv)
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
        # The proof of a whole call needs the buffer lemmas and turns. The
        # separate exclusion lemma uses the full launch module via Events.
        calls = (HERE / "specs/Lemmas/Calls.antt").read_text()
        start = calls.index("  -- A call that")
        end = calls.index("  -- ## A whole call", start)
        lines = (calls[:start] + calls[end:]).splitlines()
        calls = "\n".join(line for line in lines if not line.startswith(
            "from Rattle.macrun.specs.Lemmas.Events ")) + "\n"
        (specs / "Lemmas/Calls.antt").write_text(calls)
        for name in ("Address", "Inputs", "Moved", "NoBuffer", "Sleep"):
            rel = f"Lemmas/{name}.antt"
            shutil.copyfile(HERE / "specs" / rel, specs / rel)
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
        sendto = (HERE / "specs/Lemmas/SendTo.antt").read_text()
        if args.plant_sendto:
            claim = {
                "length": "is_moved (record example { arguments = [ 7, 5, 0x4000, 1, 15 ] }) ≡ true",
                "result": "(call_of sendto_row).allows [] (exchange (λ _. 0) example (pos 6)) ≡ true",
                "retry": "remaining (range 4096 5) (pos 2) ≡ range 4101 0",
            }[args.plant_sendto]
            sendto += f"\npub wrong_sendto : {claim}\nwrong_sendto = refl\n"
        (specs / "Lemmas/SendTo.antt").write_text(sendto)
        commands = (HERE / "specs/Lemmas/Commands.antt").read_text()
        if args.plant_command:
            commands += """
pub malformed_setter :
    is_moved (record (descriptor "fcntl_setlk" 3 6 4096 set_lock) {
      filled = [ range 4096 32 ];
    }) ≡ true
malformed_setter = refl
"""
        (specs / "Lemmas/Commands.antt").write_text(commands)
        for name, mutant, claim in (
            ("OpenFile", "openat" if args.plant_openat else "",
             "is_moved (record opening { arguments = [ 0xFFFF_FF9C, 0x100, 420 ]; }) ≡ true"),
            ("Receive", "receive" if args.plant_receive else "",
             "is_moved (record example { sent = [ range 0x1_0000_3001 4 ]; }) ≡ true"),
        ):
            rel = f"Lemmas/{name}.antt"
            source = (HERE / "specs" / rel).read_text()
            if mutant:
                source += f"\npub wrong_{mutant} : {claim}\nwrong_{mutant} = refl\n"
            (specs / rel).write_text(source)
        if observation is not None:
            # The receive driver supplies a fresh capture and replays its root
            # from the resulting modules in its own temporary directory.
            shutil.copyfile(observation, specs / "Observed.antt")
            shutil.copyfile(ROOT / "macos/proofs/receive/Trace.antt", specs / "Trace.antt")
        modules = sorted((specs / "Lemmas").glob("*.antt"))
        (specs / "Lemmas.antt").write_text("".join(f"pub mod {p.stem}\n" for p in modules))
        print("Mac trace modules:", ", ".join(p.stem for p in modules), flush=True)
        command = [sys.executable, "-B", ROOT / "arm64-evidence/wc/macho/check_antt.py",
                   "--kit", args.kit, f"macrun={specs.parent}"]
        for name in ("Behavior", "Instances", "Function", "Threads"):
            src = (work / "threads" if name == "Threads"
                   else ROOT / "rattle/compiler/backend/refinement" / name.lower() / "src")
            command += ["--on", f"Rattle{name}={src}", "--rename", f"Rattle{name}=Rattle{name}"]
        if observation is not None:
            import os
            return subprocess.run([*command, "--keep"],
                                  env={**os.environ, "TMPDIR": str(observation.parent)}).returncode
        return subprocess.run(command).returncode


if __name__ == "__main__":
    sys.exit(main())
