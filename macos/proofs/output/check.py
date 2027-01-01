#!/usr/bin/env python3
# SPDX-License-Identifier: Apache-2.0
"""Check startup, stdout and the exit request for four replies to one write."""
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

ROOT = entry.PREFIX + "Output."
TRIAL = "Output.trial"


def observed(image, program):
    fields = runtime.extract(image, program, constant=True)
    for name in ("head", "stack", "mov", "tail"):
        del fields[name]
    data = program.read_bytes()
    segments, _ = runtime.holds.mach(data)
    symbols = validate.symbols(image)
    (main, size), = [(fields["base"] + addr, n) for name, addr, n in symbols if name == "app::main"]
    (write, length), = [(fields["base"] + addr, n) for name, addr, n in symbols if name == "_write"]
    if (main, size, length) != (fields["main"], 520, 20):
        raise ValueError("unexpected main or _write layout")
    offset = validate.check(image, program, ["app::main"])["app::main"]

    def block(lo, hi):
        return struct.unpack_from(f"<{(hi - lo) // 4}I", data, offset + lo)

    def words(pc, n):
        at = runtime.holds.offset_of(segments, pc, n * 4)
        return struct.unpack_from(f"<{n}I", data, at)

    # Inline stubs are in patch order. Locate _write independently of its branch target.
    elf = image.read_bytes()
    loads, size, _, _ = runtime.holds.image_of(elf)
    sites = [main + n for n in range(0, size, 4)
             if runtime.holds.number(elf, loads[1]["offset"] + n, 4) == 0xd4000001]
    stub = main + size + 40 * sites.index(write + 8)
    stream = segments["__RDATA"]["address"] + 0x438
    start = fields["base"] + fields["entry"]
    if (start, fields["call"], fields["stub"]) != (main + 0x210, start + 0x240, main + size + 160):
        raise ValueError("unexpected O3 startup layout")
    fields.update(startup=words(start, 0x240 // 4), stubs=words(main + size, 40))
    fields.update(head=block(0, 0xc), before=block(0x10, 0x58), after=block(0x58, 0x7c),
                  flush=block(0x190, 0x1a8), returning=block(0x120, 0x14c),
                  stream=stream, pending=words(stream, 1)[0],
                  write=write, wrapper=words(write, 5), write_stub=stub, write_words=words(stub, 10))
    return fields


def control(kit, work, image, program, fields):
    """Change MOV X16, #0xa41 to #0xa42 in an unexecuted copy."""
    data = bytearray(program.read_bytes())
    segments, _ = runtime.holds.mach(data)
    at = runtime.holds.offset_of(segments, fields["main"] + 0x40, 4)
    if struct.unpack_from("<I", data, at)[0] != 0xd2814830:
        raise ValueError("unexpected output instruction")
    struct.pack_into("<I", data, at, 0xd2814850)
    changed = work / "changed"
    changed.write_bytes(data)
    _, size, _, _ = runtime.holds.image_of(image.read_bytes())
    command = [kit / "share/rattle/host/rattle-mac-check", image]
    args = ["0", str(size), str(fields["rat_gate"]), str(fields["key"])]
    subprocess.run([*command, program, *args], check=True)
    run = subprocess.run([*command, changed, *args], capture_output=True, text=True)
    if run.returncode != 1 or "segments differ from the image" not in run.stderr:
        raise ValueError(f"expected a file mismatch, got {run}")
    print("refused changed output instruction:", run.stderr.strip())


def replay(kit, work, fields):
    specs = [runtime.module(work, fields), HERE.parent / "Runtime.antt", HERE / "Output.antt"]
    out = entry.elaborate(kit, work, runtime.processor(work), specs)
    entry.modules(out, work / "modules", [ROOT + "checked"])
    checker = kit / "bin/antt-core"
    print("antt-core SHA256", digest(checker))
    trial = work / "trial.core.antt"
    for first in (65, 66):
        goal = f'"{TRIAL}" : "{ROOT}Claim" (\\nat {first})'
        trial.write_text(f'{goal}\n"{TRIAL}" = "{ROOT}checked"\n')
        run = subprocess.run([checker, "--kernel", "new", "--allow-native-ext", "nat,char,string",
                              "-j", "3", "--show", TRIAL, "modules", trial.name],
                             cwd=work, capture_output=True, text=True)
        if first == 65:
            lines = run.stdout.splitlines()
            if (run.returncode or len(lines) < 3 or lines[-1] != "passed"
                    or lines[-3] != goal or not lines[-2].endswith("; axioms: none")):
                raise ValueError(f"output proof failed\n{run.stdout[-800:]}\n{run.stderr[-800:]}")
            print("\n".join(lines[:4] + lines[-3:]))
        else:
            reason = rejected(run.returncode, run.stdout + run.stderr, TRIAL)
            print(f"refused B in place of A at {TRIAL} ({reason})")


def build(kit, work):
    """Use the installed library proofs. Require a new application verdict without fallback."""
    sys.path.insert(0, str(kit / "share/rattle/host"))
    import build as host
    from proof import project_files

    source = HERE / "app.crates"
    crates = host.roots(source)
    inputs = host.inputs(source, crates)
    cache = work / "cache"
    cache.mkdir(mode=0o700)
    program, image = work / "app", work / "image.elf"
    record = host.link_verdict(work, program, crates, inputs, False, project_files(crates),
                               cache, "o3", True, reuse_only=True)
    host.require_unchanged(inputs, "during compilation")
    files = {"source/app": HERE / "main.rt", "compiler": host.COMPILER, "linker": host.NATIVE,
             "checker": host.CHECKER, "image": image, "output": program,
             "verdict.mir": work / "program.mir", "transformed.mir": work / "transformed.mir"}
    if (record != json.loads((HERE / "record.json").read_bytes()) or not record["file_check"]
            or {key: digest(path) for key, path in files.items()} != record["inputs"]):
        raise ValueError("the checked O3 build differs from output/record.json")
    subprocess.run(["/usr/bin/codesign", "--verify", "--strict", program], check=True)
    print("checked MIR SHA256", digest(files["verdict.mir"]))
    return image, program


def check(kit, work):
    native(kit / "bin/antt-core")
    image, program = build(kit, work)
    fields = observed(image, program)
    control(kit, work, image, program, fields)
    replay(kit, work, fields)
    if digest(program) != json.loads((HERE / "record.json").read_bytes())["inputs"]["output"]:
        raise ValueError("the executable changed during checking")
    run = subprocess.run([program], capture_output=True, timeout=10)
    if run.returncode or run.stdout != b"A\n" or run.stderr:
        raise ValueError(f"unexpected stdout run: {run}")
    print(f"observed stdout {run.stdout!r}, exit 0")
    empty = work / "empty"
    empty.touch()
    with empty.open("rb") as readonly:
        run = subprocess.run([program], stdout=readonly, stderr=subprocess.PIPE, timeout=10)
    if run.returncode != 1 or empty.read_bytes() or run.stderr:
        raise ValueError(f"unexpected read-only run: {run}")
    print("observed read-only stdout unchanged, exit 1. No Mac process theorem.")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--kit", required=True, type=Path)
    args = parser.parse_args()
    try:
        with tempfile.TemporaryDirectory() as work:
            check(args.kit.resolve(strict=True), Path(work).resolve())
    except (OSError, ValueError, subprocess.SubprocessError) as error:
        parser.exit(1, f"output: {error}\n")
