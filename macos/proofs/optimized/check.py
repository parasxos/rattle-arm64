#!/usr/bin/env python3
# SPDX-License-Identifier: Apache-2.0
"""Check one strict O3 verdict, transformed body and signed file through exit_group."""
import argparse
import json
from pathlib import Path
import shutil
import struct
import subprocess
import sys
import tempfile

HERE = Path(__file__).resolve().parent
PROJECT = HERE.parent / "constant"
sys.path[:0] = [str(HERE.parent), str(HERE.parents[1])]
import entry
import runtime
import validate
from install import digest, native, rejected

ROOT = entry.PREFIX + "Optimized."
TRIAL = "Optimized.trial"


def observed(work, program):
    """Extract the actual signed words at independent ELF symbol addresses."""
    image = work / "image.elf"
    fields = runtime.extract(image, program, constant=True)
    for name in ("head", "stack", "mov", "tail"):
        del fields[name]
    data = program.read_bytes()
    words, calls, segments = runtime.holds.check(image.read_bytes(), data, native=True)
    symbols = validate.symbols(image)
    (main, size), = [(fields["base"] + addr, n) for name, addr, n in symbols if name == "app::main"]
    (action,) = [fields["base"] + addr for name, addr, n in symbols if name == "_ignore_action"]
    if (main, size) != (fields["main"], 8) or fields["base"] + fields["entry"] != main + 16:
        raise ValueError("unexpected O3 main or entry")
    offset = validate.check(image, program, ["app::main"])["app::main"]

    def text(lo, hi):
        at = runtime.holds.offset_of(segments, main + lo, hi - lo)
        return struct.unpack_from(f"<{(hi - lo) // 4}I", data, at)

    at = 32
    commands = []
    for _ in range(runtime.holds.number(data, 16, 4)):
        kind, length = struct.unpack_from("<II", data, at)
        if kind == 0x19 and data[at + 8:at + 24].rstrip(b"\0") == b"__RTEXT":
            commands.append(data[at:at + length])
        at += length
    command, = commands
    mov, ret = text(0, 8)
    fields.update(action=action, mov=mov, ret=ret, body=data[offset:offset + 8],
                  command=command, file_size=len(data), code=4 * words, calls=calls, offset=offset,
                  argv=text(0x10, 0xdc), sysinfo=text(0xdc, 0xe0)[0], startup=text(0xe0, 0x250),
                  stubs=text(4 * words, 4 * words + 160),
                  before=(work / "program.mir").read_bytes()[:-8],
                  after=(work / "transformed.mir").read_bytes()[:-8])
    return fields


def elaborate(kit, work, fields):
    specs = [runtime.module(work, fields), HERE.parent / "Runtime.antt",
             HERE.parents[1] / "modes/optimised/Pack.antt", HERE / "Startup.antt",
             HERE / "Optimized.antt"]
    out = entry.elaborate(kit, work, runtime.processor(work), specs)
    quotes = out / "quotes.contracts.cache"
    quotes.mkdir()
    for name in ("Quoted-app.oantt", "Quoted-core.oantt"):
        shutil.copyfile(work / "program.mir.cache" / name, quotes / name)
    entry.modules(out, work / "modules", ["Quoted-app.code", "Quoted-core.code", ROOT + "joined"])


def match(candidate, expected):
    if digest(candidate) != expected:
        raise ValueError("Mach-O SHA256 differs from the signed O3 build")


def checked(kit, work, record):
    """Keep the original and the transformed body from one strict O3 build."""
    sys.path.insert(0, str(kit / "share/rattle/host"))
    import build
    from proof import project_files
    from proof_cache import NotProved

    source = PROJECT / "app.crates"
    crates = build.roots(source)
    checked_inputs = build.inputs(source, crates)
    cache = work / "cache"
    cache.mkdir(mode=0o700)
    program = work / "app"
    try:
        actual = build.link_verdict(work, program, crates, checked_inputs, False, project_files(crates),
                                    cache, "o3", True, reuse_only=True)
    except NotProved as error:
        raise ValueError("need matching logic and core proof records") from error
    build.require_unchanged(checked_inputs, "during compilation")
    if (actual["writer"] != "rattle-native" or not actual["file_check"] or actual["level"] != "o3"
            or actual["settings"] != ["-O3", "--whole-program"] or actual["attempt"] != 1
            or actual["fallbacks"] or actual["retries"] or actual["thread_starts"]):
        raise ValueError("need the first strict whole-program O3 attempt and checked native link")
    if actual != record:
        raise ValueError("the O3 build differs from optimized/record.json")
    files = {"source/app": PROJECT / "main.rt", "compiler": build.COMPILER, "linker": build.NATIVE,
             "checker": build.CHECKER, "image": work / "image.elf", "output": program,
             "verdict.mir": work / "program.mir", "transformed.mir": work / "transformed.mir"}
    if {key: digest(path) for key, path in files.items()} != actual["inputs"]:
        raise ValueError("files differ from the build record")
    baseline = json.loads((PROJECT / "record.json").read_bytes())["inputs"]
    for key in ("source/app", "verdict.mir"):
        if actual["inputs"][key] != baseline[key]:
            raise ValueError(f"{key} differs from the baseline")
    for name in ("Program.oantt", "Quoted-app.oantt", "Quoted-core.oantt"):
        if digest(work / "program.mir.cache" / name) != digest(work / "image.elf.cache" / name):
            raise ValueError(f"{name} differs between verdicts")
    subprocess.run(["/usr/bin/codesign", "--verify", "--strict", program], check=True)
    print("Checked strict whole-program O3 build, rattle-native link and signature.")
    print("Baseline source and verdict MIR match. Both verdicts quote the same code.")
    return files


def controls(work, files, fields, expected):
    """Reject copies with a different branch or literal. Run neither."""
    original = files["output"].read_bytes()
    command = [files["checker"], files["image"]]
    args = ["0", str(fields["code"]), str(fields["rat_gate"]), str(fields["key"])]
    subprocess.run([*command, files["output"], *args], check=True)
    print("rattle-mac-check accepted the O3 image and file")
    changes = {}
    for name, pos, word, delta, diagnostic in (
        ("sysinfo", 0xdc, 0x14002559, -1, "code is wrong"),
        ("mov", 0, 0xd2800549, 32, "segments differ from the image"),
    ):
        at = fields["offset"] + pos
        if fields[name] != word or struct.unpack_from("<I", original, at)[0] != word:
            raise ValueError(f"unexpected {name} instruction")
        data = bytearray(original)
        struct.pack_into("<I", data, at, word + delta)
        changed = work / f"changed-{name}"
        changed.write_bytes(data)
        try:
            match(changed, expected)
        except ValueError as error:
            print(f"refused changed {name} file:", error)
        else:
            raise ValueError("changed executable accepted")
        run = subprocess.run([*command, changed, *args], capture_output=True, text=True)
        if run.returncode != 1 or diagnostic not in run.stderr:
            raise ValueError(f"expected a file mismatch, got {run}")
        print(run.stderr.strip())
        changes[name], = struct.unpack_from("<I", changed.read_bytes(), at)
    return changes


def replay(kit, work, fields, changes):
    checker = kit / "bin/antt-core"
    print("antt-core SHA256", digest(checker))
    trial = work / "trial.core.antt"
    observed = entry.PREFIX + "Observed."
    args = f'"Quoted-app.code" "Quoted-core.code" "{observed}before" "{observed}after"'
    path = f'"{observed}sysinfo" "{observed}mov" (\\nat 42)'
    claim = f'"{ROOT}Joined" {args} {path}'
    # A changed word tests the execution lemma by itself, independently of
    # the MIR and encoder. A changed MIR tests the joined statement.
    trials = [(None, claim, "joined"),
              ("transformed literal", claim.replace('after"', 'changed"'), "joined")]
    for name in ("sysinfo", "mov"):
        changed = path.replace(f'"{observed}{name}"', f'(\\nat {changes[name]})')
        trials.append((f"{name} {changes[name]:#x} for {fields[name]:#x}",
                       f'"{ROOT}Path" {changed}', "continuous"))
    for control, statement, proof in trials:
        goal = f'"{TRIAL}" : {statement}'
        trial.write_text(f'{goal}\n"{TRIAL}" = "{ROOT}{proof}"\n')
        run = subprocess.run([checker, "--kernel", "new", "--allow-native-ext", "nat,char,string",
                              "-j", "3", "--show", TRIAL, "modules", trial.name],
                             cwd=work, capture_output=True, text=True, timeout=90)
        if control is None:
            lines = run.stdout.splitlines()
            if (run.returncode or len(lines) < 7 or lines[-1] != "passed"
                    or lines[-3] != goal or not lines[-2].endswith("; axioms: none")):
                raise ValueError(f"O3 proof failed\n{run.stdout[-800:]}\n{run.stderr[-800:]}")
            print("\n".join(lines[:4] + lines[-3:]))
        else:
            reason = rejected(run.returncode, run.stdout + run.stderr, TRIAL)
            print(f"refused {control} at {TRIAL} ({reason})")


def check(kit, work, candidate):
    native(kit / "bin/antt-core")
    record = json.loads((HERE / "record.json").read_bytes())
    expected = record["inputs"]["output"]
    if candidate:
        match(candidate, expected)
    files = checked(kit, work, record)
    program = files["output"]
    fields = observed(work, program)
    if fields["after"][40] != 42:
        raise ValueError("unexpected transformed literal")
    fields["changed"] = fields["after"][:40] + bytes([43]) + fields["after"][41:]
    changes = controls(work, files, fields, expected)
    elaborate(kit, work, fields)
    replay(kit, work, fields, changes)
    match(program, expected)
    if candidate:
        if candidate.read_bytes() != program.read_bytes():
            raise ValueError("the supplied file differs from the checked file")
        print("Supplied file matches every byte of the checked O3 build.")
    run = subprocess.run([program], capture_output=True, timeout=10)
    if run.returncode != 42 or run.stdout or run.stderr:
        raise ValueError(f"unexpected run: {run}")
    print("Observed exit 42 and no output. No Mac process theorem.")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--kit", required=True, type=Path)
    parser.add_argument("--match", type=Path, help="also check that this file has identical bytes")
    args = parser.parse_args()
    try:
        with tempfile.TemporaryDirectory() as work:
            check(args.kit.resolve(strict=True), Path(work).resolve(), args.match)
    except (OSError, ValueError, subprocess.SubprocessError) as error:
        parser.exit(1, f"optimized: {error}\n")
