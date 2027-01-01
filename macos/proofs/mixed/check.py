#!/usr/bin/env python3
# SPDX-License-Identifier: Apache-2.0
"""Build a baseline caller and an O3 dependency, then check their signed Mac code."""
import argparse
import json
import os
from pathlib import Path
import struct
import subprocess
import sys
import tempfile

HERE = Path(__file__).resolve().parent
MAC = HERE.parents[1]
sys.path[:0] = [str(HERE.parent), str(MAC / "modes"), str(MAC)]
import entry
import mode
import runtime
import validate
from install import digest, native, rejected

ROOT = "Rattle-mixed-specs.Mixed."
TRIAL = "Mixed.boundary"


def build(kit, work):
    """The object interface always reads core. This project needs just an empty prelude."""
    compiler = kit / "bin/rattle-host"
    writer = kit / "bin/rattle-native"

    def run(kind, name, output, *args, refuse=False):
        cmd = [compiler, kind, "--threads", "2", "--crate-name", name, "--library-crates", "core",
               "--output", output, *args]
        p = subprocess.run(cmd, cwd=work, text=True, stdin=subprocess.DEVNULL, capture_output=True)
        if refuse:
            error = "error: `app` was compiled against another version of `helper`"
            if p.returncode != 1 or error not in p.stderr.splitlines() or (work / output).exists():
                raise ValueError(f"expected a helper version refusal, got {p}")
            print(error, "(expected)")
        elif p.returncode or p.stdout or p.stderr.strip() not in (
                "", "note: this code is specialized, so no theorem covers it"):
            raise ValueError(f"unexpected compiler result: {p}")

    def interfaces(*deps):
        return [s for d in deps for s in ("--interface", d + ".interface",
                                          "--codegen-interface", d + ".rtc")]

    def optimize(name, source, output, *deps):
        run("bodies", name, output + ".bodies", *interfaces(*deps), HERE / source)
        run("object", name, output + ".object", "--notes", "-O3", "--no-fallback",
            output + ".bodies", *(d + ".bodies" for d in deps))

    for name, source, deps in (("core", "core.rt", ()), ("helper", "helper.rt", ("core",)),
                               ("app", "main.rt", ("core", "helper"))):
        run("interface", name, name + ".interface", *interfaces(*deps),
            "--codegen-output", name + ".rtc", HERE / source)
        if name == "app":
            run("object", name, "app.object", "--baseline", *interfaces(*deps), HERE / source)
        else:
            optimize(name, source, name, *deps)

    run("link", "app", "image.elf", "--unproved", "core.object", "helper.object", "app.object")
    program, image = work / "app", work / "image.elf"
    subprocess.run([writer, "--image", image, "-o", program, "--checked"], check=True, cwd=work)
    subprocess.run(["/usr/bin/codesign", "--strict", "--verify", program], check=True)

    # Reuse the same caller with a different signature for the same public name.
    optimize("helper", "wrong.rt", "wrong", "core")
    run("link", "app", "wrong.elf", "--unproved", "core.object", "wrong.object", "app.object",
        refuse=True)
    inputs = [HERE / name for name in ("main.rt", "helper.rt", "core.rt", "wrong.rt")]
    inputs += [work / (name + ".object") for name in ("core", "helper", "app", "wrong")]
    return {p.name: digest(p) for p in [compiler, writer, *inputs, image, program]}


def observed(work):
    image, program = work / "image.elf", work / "app"
    data = program.read_bytes()
    _, _, segments = runtime.holds.check(image.read_bytes(), data, native=True)
    base = segments["__RRO"]["address"]
    names = {"app::main": 64, "helper::value": 68, "helper::inner": 8, "_overflow": 8}
    offsets = validate.check(image, program, names)
    addresses = {}
    code = {}
    for name, va, size in validate.symbols(image):
        if name in names:
            if size != names[name]:
                raise ValueError(f"unexpected size of {name}")
            addresses[name] = base + va
            code[name] = data[offsets[name]:offsets[name] + size]
    if (not code["app::main"].startswith(mode.FRAME)
            or mode.library_generator(code["helper::value"]) != "o3"):
        raise ValueError("the baseline and O3 prologues do not match")
    # Locate BL main independently of its branch target, from the end of _start.
    start, = [(base + va, size) for name, va, size in validate.symbols(image) if name == "_start"]
    call = sum(start) - 24
    site = runtime.holds.offset_of(segments, call, 12)
    launch = struct.unpack_from("<3I", data, site)
    value = struct.unpack("<17I", code["helper::value"])
    if value[13] != 0xAA0203E9:
        raise ValueError("expected MOV X9, X2")
    return dict(call=call, launch=launch, main=addresses["app::main"], value=addresses["helper::value"],
                inner=addresses["helper::inner"], overflow=addresses["_overflow"],
                caller=struct.unpack("<16I", code["app::main"]), callee=value,
                leaf=struct.unpack("<2I", code["helper::inner"]),
                brk=struct.unpack_from("<I", code["_overflow"])[0],
                move=value[13], wrong=value[13] ^ 9)


def elaborate(kit, work, fields):
    specs = work / "specs"
    specs.mkdir()
    runtime.module(specs, fields)
    (specs / "Mixed.antt").write_bytes((HERE / "Mixed.antt").read_bytes())
    command = [sys.executable, "-IB", entry.ROOT / "arm64-evidence/wc/macho/check_antt.py",
               "--kit", kit, "--keep", "--threads", "2", f"mixed={specs}"]
    for name, folder in runtime.processor(work):
        command += ["--on", f"{name}={folder}", "--rename", f"{name}={name}"]
    subprocess.run(command, env={**os.environ, "TMPDIR": str(work)}, check=True)
    out, = work.glob("check_antt.*/out")
    entry.modules(out, work / "modules", [ROOT + "checked"])


def kernel(kit, work, fields):
    trial = work / "trial.core.antt"
    for field in ("move", "wrong"):
        goal = f'"{TRIAL}" : "{ROOT}Claim" (\\nat {fields[field]})'
        trial.write_text(f'{goal}\n"{TRIAL}" = "{ROOT}checked"\n')
        p = subprocess.run([kit / "bin/antt-core", "--kernel", "new", "--allow-native-ext",
                            "nat,char,string", "-j", "2", "--show", TRIAL, "modules", trial.name],
                           cwd=work, text=True, capture_output=True, timeout=180)
        if field == "wrong":
            print("return in X0 refused", rejected(p.returncode, p.stdout + p.stderr, TRIAL))
        else:
            lines = p.stdout.splitlines()
            if (p.returncode or len(lines) < 3 or lines[-1] != "passed" or lines[-3] != goal
                    or not lines[-2].endswith("; axioms: none")):
                raise ValueError(f"mixed proof failed\n{p.stdout[-800:]}\n{p.stderr[-800:]}")
            print(TRIAL, "passed without axioms")


def verify(kit, work):
    native(kit / "bin/antt-core")
    record = build(kit, work)
    if record != json.loads((HERE / "record.json").read_text()):
        raise ValueError(f"unexpected mixed build: {record}")
    fields = observed(work)
    elaborate(kit, work, fields)
    kernel(kit, work, fields)
    if record["app"] != digest(work / "app"):
        raise ValueError("signed file changed")
    result = subprocess.run([work / "app"], stdin=subprocess.DEVNULL, capture_output=True, timeout=10)
    if result.returncode != 42 or result.stdout or result.stderr:
        raise ValueError(f"unexpected run: {result}")
    print(record["app"], "exited with 42 and no output")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--kit", required=True, type=Path)
    args = parser.parse_args()
    try:
        with tempfile.TemporaryDirectory() as work:
            verify(args.kit.resolve(strict=True), Path(work).resolve())
    except (OSError, ValueError, KeyError, subprocess.SubprocessError) as error:
        raise SystemExit(f"mixed: {error}")
