#!/usr/bin/env python3
# SPDX-License-Identifier: Apache-2.0
"""Check both paths through one linked local function and reject a retargeted B.NE."""
import argparse
import json
from pathlib import Path
import struct
import subprocess
import sys
import tempfile

HERE = Path(__file__).resolve().parent
sys.path[:0] = [str(HERE.parent), str(HERE.parents[1])]
import entry
import runtime
import validate
from install import digest, native, rejected

ROOT = entry.PREFIX + "Branch."
TRIAL = "Branch.trial"


def checked(kit, work):
    """Build the application with the packed core proof and no Quick fallback."""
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
        raise ValueError("the Quick build differs from branch/record.json")
    files = {"source/app": HERE / "main.rt", "compiler": build.COMPILER, "linker": build.NATIVE,
             "checker": build.CHECKER, "image": image, "output": program,
             "verdict.mir": work / "program.mir", "transformed.mir": work / "transformed.mir"}
    if {key: digest(path) for key, path in files.items()} != record["inputs"]:
        raise ValueError("the files differ from the build record")
    subprocess.run(["/usr/bin/codesign", "--verify", "--strict", program], check=True)
    return files


def observed(image, program):
    """Locate functions by ELF symbols, independently of the linked branch displacements."""
    fields = runtime.extract(image, program, constant=True)
    for name in ("head", "stack", "mov", "tail"):
        del fields[name]
    data = program.read_bytes()
    names = ("app::main", "app::choose")
    offsets = validate.check(image, program, names)
    symbols = {name: (fields["base"] + addr, size) for name, addr, size in validate.symbols(image)}
    if symbols["app::main"] != (fields["main"], 84) or symbols["app::choose"][1] != 40:
        raise ValueError("unexpected main or choose symbol")
    words, calls, _ = runtime.holds.check(image.read_bytes(), data, native=True)
    at = 32
    commands = []
    for _ in range(runtime.holds.number(data, 16, 4)):
        kind, length = struct.unpack_from("<II", data, at)
        if kind == 0x19 and data[at + 8:at + 24].rstrip(b"\0") == b"__RTEXT":
            commands.append(data[at:at + length])
        at += length
    command, = commands
    body = struct.unpack_from("<10I", data, offsets["app::choose"])
    fields.update(command=command, file_size=len(data), code=4 * words, calls=calls,
                  offset=offsets["app::main"],
                  caller=struct.unpack_from("<21I", data, offsets["app::main"]),
                  choose=symbols["app::choose"][0], choose_offset=offsets["app::choose"],
                  test=body[:4], branch=body[4], fall=body[5:7], taken=body[7:])
    return fields


def control(work, files, fields):
    """Retarget B.NE from the subtraction to the following MOV. Never run this copy."""
    data = bytearray(files["output"].read_bytes())
    at = fields["choose_offset"] + 16
    if fields["branch"] != 0x54000061:
        raise ValueError("expected B.NE +12")
    struct.pack_into("<I", data, at, fields["branch"] + (1 << 5))
    changed = work / "changed"
    changed.write_bytes(data)
    command = [files["checker"], files["image"]]
    args = ["0", str(fields["code"]), str(fields["rat_gate"]), str(fields["key"])]
    subprocess.run([*command, files["output"], *args], check=True)
    run = subprocess.run([*command, changed, *args], capture_output=True, text=True)
    if run.returncode != 1 or "segments differ from the image" not in run.stderr:
        raise ValueError(f"expected a file mismatch, got {run}")
    print(run.stderr.strip())
    return struct.unpack_from("<I", changed.read_bytes(), at)[0]


def replay(kit, work, fields, changed):
    fields["changed"] = changed
    specs = [runtime.module(work, fields), HERE.parent / "Runtime.antt", HERE / "Branch.antt"]
    out = entry.elaborate(kit, work, runtime.processor(work), specs)
    entry.modules(out, work / "modules", [ROOT + "both"])
    checker = kit / "bin/antt-core"
    print("antt-core SHA256", digest(checker))
    trial = work / "trial.core.antt"
    for word in (fields["branch"], changed):
        goal = f'"{TRIAL}" : "{ROOT}Claim" (\\nat {word})'
        trial.write_text(f'{goal}\n"{TRIAL}" = "{ROOT}both"\n')
        run = subprocess.run([checker, "--kernel", "new", "--allow-native-ext", "nat,char,string",
                              "-j", "3", "--show", TRIAL, "modules", trial.name],
                             cwd=work, capture_output=True, text=True)
        if word == fields["branch"]:
            lines = run.stdout.splitlines()
            if (run.returncode or len(lines) < 3 or lines[-1] != "passed"
                    or lines[-3] != goal or not lines[-2].endswith("; axioms: none")):
                raise ValueError(f"branch proof failed\n{run.stdout[-800:]}\n{run.stderr[-800:]}")
            print("\n".join(lines[:2] + lines[-3:]))
        else:
            reason = rejected(run.returncode, run.stdout + run.stderr, TRIAL)
            print(f"refused B.NE +16 ({word:#x}) at {TRIAL} ({reason})")


def check(kit, work):
    native(kit / "bin/antt-core")
    files = checked(kit, work)
    program = files["output"]
    fields = observed(files["image"], program)
    replay(kit, work, fields, control(work, files, fields))
    if digest(program) != json.loads((HERE / "record.json").read_bytes())["inputs"]["output"]:
        raise ValueError("the executable changed during checking")
    run = subprocess.run([program], capture_output=True, timeout=10)
    if run.returncode != 42 or run.stdout or run.stderr:
        raise ValueError(f"unexpected run: {run}")
    print("Observed exit 42 and no output. No Mac process theorem.")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--kit", required=True, type=Path)
    args = parser.parse_args()
    try:
        with tempfile.TemporaryDirectory() as work:
            check(args.kit.resolve(strict=True), Path(work).resolve())
    except (OSError, ValueError, subprocess.SubprocessError) as error:
        parser.exit(1, f"branch: {error}\n")
