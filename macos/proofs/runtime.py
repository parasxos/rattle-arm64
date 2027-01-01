#!/usr/bin/env python3
# SPDX-License-Identifier: Apache-2.0
"""Check an emitted launcher, system call patch and inline stub without executing them."""
import argparse
import hashlib
from pathlib import Path
import shutil
import struct
import subprocess
import sys
import tempfile

import entry
from install import ROOT, native, rejected

sys.path.insert(0, str(ROOT / "arm64-evidence/wc/relax"))
import holds

ARCH = entry.COMPILER / "backend/aarch64"
PREFIX = entry.PREFIX + "Runtime."
ROOTS = [PREFIX + name for name in
         ("enter", "launch", "patch", "patch_state", "bound", "substituted", "missing",
          "clear_low", "prefix", "to_gate", "through", "connected", "wrong_branch")]


def processor(work):
    """Mount the existing A64 decoder and steps, using the bootstrap's instruction types."""
    model = work / "model"
    assembler = work / "assembler"
    model.mkdir()
    assembler.mkdir()
    source = ARCH / "model/a64/src"
    for name in ("Base", "Conditions", "Insn", "Registers", "State", "Step"):
        shutil.copyfile(source / (name + ".antt"), model / (name + ".antt"))
    shutil.copytree(source / "Insn", model / "Insn")
    specs = ARCH / "assembler/specs"
    shutil.copyfile(specs / "Encoding.antt", assembler / "Encoding.antt")
    instructions = (specs / "Instructions.antt").read_text()
    (assembler / "Instructions.antt").write_text(instructions.replace(
        "Rattle.a64_assembler.types", "Rattle.a64_assembler.specs.Types"))
    # Apple's awk requires parentheses around a ternary in a print list.
    awk = (ROOT / "rattle/bootstrap/mounts/types.awk").read_text()
    expr = 'kind[name] == "enum" ? "data" : "record"'
    types = subprocess.run(["awk", awk.replace(expr, f"({expr})")], check=True, text=True,
                           input="#file instruction-. .*\n" + (ARCH / "assembler/src/instruction.rt").read_text(),
                           capture_output=True).stdout
    (assembler / "Types.antt").write_text(
        "from Prim.Native.Nat use ℕ\nfrom RattleIntegers.Integer use ℤ\n"
        "from std.Bool use Bool\nfrom std.List use List\n" + types)
    return [("a64_assembler", assembler), ("A64", model)]


def observed(kit, work):
    """Read the actual emitted words. Read symbol values independently of the branch targets."""
    builder = holds.installed(kit)
    elf, program = work / "hello.elf", work / "hello"
    builder.compile_project(kit / "bin/rattle-bootstrap", kit / "lib", ROOT / "macos/hello.rt",
                            work, elf, linux=True)
    subprocess.run([kit / "bin/rattle-native", "--image", elf, "-o", program, "--checked"], check=True)
    return module(work, extract(elf, program))


def extract(elf, program, *, constant=False):
    """Use the first system call for hello, or the final call of _start for the constant."""
    image, data = elf.read_bytes(), program.read_bytes()
    print("image SHA256", hashlib.sha256(image).hexdigest())
    print("Mach-O SHA256", hashlib.sha256(data).hexdigest())
    _, _, segments = holds.check(image, data, native=True)
    loads, size, functions, entry_address = holds.image_of(image)
    symbols = subprocess.check_output(["/usr/bin/nm", "-n", program], text=True)
    names = {row[2]: int(row[0], 16) for line in symbols.splitlines()
             if len(row := line.split()) == 3 and row[1] in ("T", "S", "D")}

    def read(address, fmt):
        return struct.unpack_from(fmt, data, holds.offset_of(segments, address, struct.calcsize(fmt)))

    start, = read(names["_rat_entry"], "<Q")
    text = segments["__TEXT"]
    for pc, length in ((start, 24), (names["_rat_gate"], 4), (names["_rat_resume"], 4)):
        if (text["rights"] != 5 or pc % 4 or pc < text["address"]
                or pc + length > text["address"] + text["file"]):
            raise ValueError("the launcher and both gate candidates must be in executable __TEXT")
    enter = names["_rat_enter"]
    if enter + 16 != start or enter < text["address"]:
        raise ValueError("this fixture needs _rat_enter immediately before the launcher")
    trampoline = read(enter, "<4I")
    launcher = read(start, "<6I")
    # Use the section header for the metadata location, independently of the LDR.
    command = 32
    locations = []
    for _ in range(holds.number(data, 16, 4)):
        kind, length = struct.unpack_from("<II", data, command)
        if kind == 0x19:
            for index in range(holds.number(data, command + 64, 4)):
                at = command + 72 + 80 * index
                section, segment, address, span = struct.unpack_from("<16s16sQQ", data, at)
                if (segment.rstrip(b"\0"), section.rstrip(b"\0"), span) == (b"__TEXT", b"__rmeta", 16):
                    locations.append(address)
        command += length
    meta, = locations
    distance, gate_delta, key_delta = read(meta, "<QII")
    code = segments["__RTEXT"]
    # Both segments are contiguous, as holds.check just checked.
    sites = [n for n in range(0, size, 4)
             if holds.number(data, code["offset"] + n, 4) != holds.number(image, loads[1]["offset"] + n, 4)]
    if not sites:
        raise ValueError("the file has no patched system call")
    index, extra = 0, {}
    if constant:
        # In this baseline image main is first. _start ends with BL main,
        # MOV X0, X9, MOV X8, #94, SVC. The proof checks the actual path.
        end, = [end for first, end in functions if loads[1]["address"] + first == entry_address]
        index = sites.index(end - 4)
        main = code["address"]
        call = main + end - 16
        extra = dict(call=call, bl=read(call, "<I")[0], main=main, head=read(main, "<5I"),
                     stack=read(main + 24, "<I")[0], mov=read(main + 28, "<I")[0],
                     tail=read(main + 32, "<5I"), exit=read(call + 4, "<3I"))
    site = code["address"] + sites[index]
    patch, = read(site, "<I")
    # These fixtures have inline stubs in site order. Use the independent code end.
    stub = code["address"] + size + 40 * index
    if "__RSTUBS" in segments or size + 40 * (index + 1) > code["file"]:
        raise ValueError("this example needs inline stubs")
    words = read(stub, "<10I")
    return dict(enter=enter, start=start, meta=meta, distance=distance, base=segments["__RRO"]["address"],
                entry=entry_address, site=site, patch=patch, stub=stub, gate_delta=gate_delta,
                key_delta=key_delta, key=names["_rat_key_offset"], rat_gate=names["_rat_gate"],
                rat_resume=names["_rat_resume"], trampoline=trampoline, launcher=launcher, words=words, **extra)


def module(work, fields):
    source = work / "Observed.antt"
    with source.open("w") as out:
        print("from Prim.Native.Nat use ℕ\nfrom std.List use List, [], ◌∷◌", file=out)
        for name, value in fields.items():
            ty = "ℕ" if isinstance(value, int) else "List ℕ"
            body = hex(value) if isinstance(value, int) else "[ " + ", ".join(map(hex, value)) + " ]"
            print(f"abbrev pub {name} : {ty}\n{name} = {body}", file=out)
            print(name, body, flush=True)
    return source


def replay(kit, work, out):
    folder = work / "modules"
    entry.modules(out, folder, ROOTS)
    checker = kit / "bin/antt-core"
    for name in ("rat_gate", "rat_resume"):
        test = work / "gate.core.antt"
        test.write_text(f'"Runtime.gate" : "{PREFIX}Gate" "{entry.PREFIX}Observed.{name}"\n'
                        f'"Runtime.gate" = "{PREFIX}connected"\n')
        names = ["Runtime.gate"] + (ROOTS if name == "rat_gate" else [])
        show = [arg for root in names for arg in ("--show", root)]
        run = subprocess.run([checker, "--kernel", "new", "--allow-native-ext", "nat,char,string",
                              "-j", "3", *show, folder, test], capture_output=True, text=True)
        if name == "rat_gate":
            lines = run.stdout.splitlines()
            if (run.returncode or not lines or lines[-1] != "passed"
                    or sum(line.endswith("; axioms: none") for line in lines) != len(names)):
                raise ValueError(f"runtime proof failed\n{run.stdout[-800:]}\n{run.stderr[-800:]}")
            print("passed without axioms:", ", ".join(names))
        else:
            reason = rejected(run.returncode, run.stdout + run.stderr, "Runtime.gate")
            print(f"refused _rat_resume in place of _rat_gate ({reason})")


def check(kit, work):
    native(kit / "bin/antt-core")
    modules = [observed(kit, work), Path(__file__).with_name("Runtime.antt")]
    replay(kit, work, entry.elaborate(kit, work, processor(work), modules))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--kit", required=True, type=Path)
    args = parser.parse_args()
    with tempfile.TemporaryDirectory() as work:
        check(args.kit.resolve(strict=True), Path(work).resolve())
