#!/usr/bin/env python3
# SPDX-License-Identifier: Apache-2.0
"""Check Quick startup, both paths of a linked function and the exit request."""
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
    print("checked Quick build record and strict signature")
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
    words, calls, segments = runtime.holds.check(image.read_bytes(), data, native=True)
    main = fields["main"]

    def text(lo, hi):
        offset = runtime.holds.offset_of(segments, main + lo, hi - lo)
        return struct.unpack_from(f"<{(hi - lo) // 4}I", data, offset)

    # _start follows choose. A null auxiliary vector jumps over the vDSO
    # lookup. Keep the first patch separate for the kernel control.
    fields.update(argv=text(0x90, 0x15c), sysinfo=text(0x15c, 0x160)[0],
                  auxv=text(0x160, 0x1a0), setup=text(0x4e0, 0x658),
                  stubs=text(4 * words, 4 * words + 160))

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
    """Retarget one instruction per copy. Neither copy is executed."""
    original = files["output"].read_bytes()
    command = [files["checker"], files["image"]]
    args = ["0", str(fields["code"]), str(fields["rat_gate"]), str(fields["key"])]
    subprocess.run([*command, files["output"], *args], check=True)
    print("rattle-mac-check accepted the Quick image and file")
    changes = {}
    for name, at, expected, delta, diagnostic in (
        ("sysinfo", fields["offset"] + 0x15c, 0x140031c9, -1, "code is wrong"),
        ("branch", fields["choose_offset"] + 16, 0x54000061, 1 << 5, "segments differ from the image"),
    ):
        if fields[name] != expected or struct.unpack_from("<I", original, at)[0] != expected:
            raise ValueError(f"unexpected {name} instruction")
        data = bytearray(original)
        struct.pack_into("<I", data, at, expected + delta)
        changed = work / f"changed-{name}"
        changed.write_bytes(data)
        run = subprocess.run([*command, changed, *args], capture_output=True, text=True)
        if run.returncode != 1 or diagnostic not in run.stderr:
            raise ValueError(f"expected a file mismatch, got {run}")
        print(run.stderr.strip())
        changes[name], = struct.unpack_from("<I", changed.read_bytes(), at)
    return changes


def replay(kit, work, fields, changes):
    fields.update(changed=changes["branch"], redirected=changes["sysinfo"])
    specs = [runtime.module(work, fields), HERE.parent / "Runtime.antt",
             HERE / "Startup.antt", HERE / "Branch.antt"]
    out = entry.elaborate(kit, work, runtime.processor(work), specs)
    entry.modules(out, work / "modules", [ROOT + "both"])
    checker = kit / "bin/antt-core"
    print("antt-core SHA256", digest(checker))
    trial = work / "trial.core.antt"
    for name in (None, "sysinfo", "branch"):
        words = [changes[key] if key == name else fields[key] for key in ("sysinfo", "branch")]
        goal = f'"{TRIAL}" : "{ROOT}Path" (\\nat {words[0]}) (\\nat {words[1]})'
        trial.write_text(f'{goal}\n"{TRIAL}" = "{ROOT}continuous"\n')
        run = subprocess.run([checker, "--kernel", "new", "--allow-native-ext", "nat,char,string",
                              "-j", "3", "--show", ROOT + "both", "--show", TRIAL, "modules", trial.name],
                             cwd=work, capture_output=True, text=True)
        if name is None:
            lines = run.stdout.splitlines()
            # Each --show first lists that root's entire dependency closure.
            both = f'"{ROOT}both" : "{ROOT}Claim" "{entry.PREFIX}Observed.branch"'
            if (run.returncode or len(lines) < 9 or lines[-1] != "passed"
                    or lines[-3] != goal or not lines[-2].endswith("; axioms: none")
                    or both not in lines or not lines[lines.index(both) + 1].endswith("; axioms: none")):
                raise ValueError(f"branch proof failed\n{run.stdout[-800:]}\n{run.stderr[-800:]}")
            first = lines.index(both)
            print("\n".join(lines[:4] + lines[first:first + 2] + lines[-3:]))
        else:
            reason = rejected(run.returncode, run.stdout + run.stderr, TRIAL)
            print(f"refused {name} {changes[name]:#x} in place of {fields[name]:#x} at {TRIAL} ({reason})")
            print((run.stdout + run.stderr).strip().splitlines()[-1])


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
