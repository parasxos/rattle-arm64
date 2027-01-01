#!/usr/bin/env python3
# SPDX-License-Identifier: Apache-2.0
"""Check the linked byte specialization of identity in one pinned Quick build."""
import argparse
import json
from pathlib import Path
import struct
import subprocess
import sys
import tempfile

HERE = Path(__file__).resolve().parent
MAC = HERE.parents[1]
sys.path[:0] = [str(HERE.parent), str(MAC / "proofs"), str(MAC)]
import entry
import mode
import runtime
import validate
from install import digest, native, rejected

ROOT = entry.PREFIX + "Specialized."
TRIAL = "Quick.trial"


def checked(kit, work):
    """Retain the successful verdict's two MIR files and image in this directory."""
    sys.path.insert(0, str(kit / "share/rattle/host"))
    import build
    from proof import project_files

    source = HERE / "app.crates"
    crates = build.roots(source)
    inputs = build.inputs(source, crates)
    cache = work / "cache"
    cache.mkdir(mode=0o700)
    program, image = work / "app", work / "image.elf"
    record = build.link_verdict(work, program, crates, inputs, False, project_files(crates),
                                cache, "quick", True, reuse_only=True)
    build.require_unchanged(inputs, "during compilation")
    if record != json.loads((HERE / "record.json").read_bytes()):
        raise ValueError("the Quick build differs from quick/record.json")
    files = {"source/app": HERE / "main.rt", "compiler": build.COMPILER, "linker": build.NATIVE,
             "checker": build.CHECKER, "image": image, "output": program,
             "verdict.mir": work / "program.mir", "transformed.mir": work / "transformed.mir"}
    if {key: digest(path) for key, path in files.items()} != record["inputs"]:
        raise ValueError("the files differ from the Quick build record")
    rows = mode.function_report(image, program, record, True, files["verdict.mir"])
    if [(r["name"], r["size"], r["generator"]) for r in rows if r["name"].startswith("app::")] != [
            ("app::main", 48, "quick"), ("app::identity", 12, "quick")]:
        raise ValueError("expected one main and one specialized copy")
    return files


def observed(image, program):
    # Reuse the final _start call and exit_group stub. Read this generator's
    # actual main and callee from the Mac file, located by independent ELF symbols.
    fields = runtime.extract(image, program, constant=True)
    for name in ("stack", "mov", "head", "tail"):
        del fields[name]
    fields["start_bl"] = fields.pop("bl")
    names = ("app::main", "app::identity")
    offsets = validate.check(image, program, names)
    addresses = {name: fields["base"] + addr for name, addr, _ in validate.symbols(image)
                 if name in names}
    if fields["main"] != addresses["app::main"]:
        raise ValueError("main is not the first guest function")
    data = program.read_bytes()
    main = struct.unpack_from("<12I", data, offsets["app::main"])
    extend, move, ret = struct.unpack_from("<3I", data, offsets["app::identity"])
    fields.update(head=main[:4], argument=main[5], bl=main[6], tail=main[7:],
                  instance=addresses["app::identity"], extend=extend, move=move, ret=ret)
    return fields


def replay(kit, work, fields):
    specs = [runtime.module(work, fields), MAC / "proofs/Runtime.antt", HERE / "Specialized.antt"]
    out = entry.elaborate(kit, work, runtime.processor(work), specs)
    entry.modules(out, work / "modules", [ROOT + "linked"])
    checker = kit / "bin/antt-core"
    print("antt-core SHA256", digest(checker))
    trial = work / "trial.core.antt"
    # Move the branch by one word, then change MOV X9, X0 to MOV X9, X1.
    bl, move = fields["bl"], fields["move"]
    for branch, copy, byte in ((bl, move, 42), (bl + 1, move, 42),
                               (bl, move ^ 0x10000, 42), (bl, move, 43)):
        goal = f'"{TRIAL}" : "{ROOT}Claim" (\\nat {branch}) (\\nat {copy}) (\\nat {byte})'
        trial.write_text(f'{goal}\n"{TRIAL}" = "{ROOT}linked"\n')
        run = subprocess.run([checker, "--kernel", "new", "--allow-native-ext", "nat,char,string",
                              "-j", "3", "--show", TRIAL, "modules", trial.name],
                             cwd=work, capture_output=True, text=True)
        if (branch, copy, byte) == (bl, move, 42):
            lines = run.stdout.splitlines()
            if (run.returncode or len(lines) < 3 or lines[-1] != "passed"
                    or lines[-3] != goal or not lines[-2].endswith("; axioms: none")):
                raise ValueError(f"Quick proof failed\n{run.stdout[-800:]}\n{run.stderr[-800:]}")
            print("\n".join(lines[:2] + lines[-3:]))
        else:
            reason = rejected(run.returncode, run.stdout + run.stderr, TRIAL)
            print(f"refused branch {branch:#x}, copy {copy:#x}, byte {byte} at {TRIAL} ({reason})")


def check(kit, work):
    native(kit / "bin/antt-core")
    files = checked(kit, work)
    program = files["output"]
    fields = observed(files["image"], program)
    fields.update(verdict=files["verdict.mir"].read_bytes(),
                  transformed=files["transformed.mir"].read_bytes())
    replay(kit, work, fields)
    if digest(program) != json.loads((HERE / "record.json").read_bytes())["inputs"]["output"]:
        raise ValueError("the executable changed during checking")
    result = subprocess.run([program], capture_output=True, timeout=10)
    if result.returncode != 42 or result.stdout or result.stderr:
        raise ValueError(f"unexpected run: {result}")
    print("Observed exit 42. The general HasQuickForm premise remains open.")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--kit", required=True, type=Path)
    args = parser.parse_args()
    try:
        with tempfile.TemporaryDirectory() as work:
            check(args.kit.resolve(strict=True), Path(work).resolve())
    except (OSError, ValueError, subprocess.SubprocessError) as error:
        parser.exit(1, f"quick: {error}\n")
