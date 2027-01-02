#!/usr/bin/env python3
# SPDX-License-Identifier: Apache-2.0
"""Choose a generator for a trusted Mac project. Print one JSON receipt on success."""
import argparse
import hashlib
import json
import os
from pathlib import Path
import platform
import re
import struct
import subprocess
import sys
import tempfile

MAC = Path(__file__).resolve().parents[1]
KIT = MAC.parents[2]
NATIVE = {"baseline": [], "quick": ["--quick"], "o3": ["--o3"]}


# The same signatures as macos/levels/levels.py. Quick and O3 do not use
# baseline's entry sequence, except for O3's wrapper around shared code.
FRAME = struct.pack("<II", 0xA9BF7BFD, 0x910003FD)
RET = 0xD65F03C0
LEFT = re.compile(r"^`(.+?)` is left to the baseline generator \((.+)\)$")


def wrapper(code, address):
    words = struct.unpack(f"<{len(code) // 4}I", code)
    for i in range(2, len(words) - 2):
        if words[i:i + 3] == (0x910003BF, 0xA8C17BFD, RET):
            body = i + 3 + (-(address // 4 + i + 3) % 4)
            return (body < len(words) and words[i - 2:i] == (0xAA1D03E6, 0x94000000 + body - i + 1)
                    and all(word == RET for word in words[i + 3:body]))
    return False


def generic_functions(mir):
    """Read just the verdict's item headers, as in macos/mir/read.mjs readProgram."""
    data = memoryview(mir)
    pos = 0

    def take(size):
        nonlocal pos
        start = pos
        pos += size
        if pos > len(data):
            raise ValueError("truncated verdict MIR")
        return data[start:pos]

    def count():
        first = take(1)[0]
        return first if first < 255 else int.from_bytes(take(4), "little")

    take(4)  # limits
    main = take(8)
    found_main = False
    seen, generic = set(), set()
    for _ in range(count()):
        for functions in (True, False):
            for _ in range(count()):
                item = take(8)
                name = bytes(take(count())).decode()
                payload = take(int.from_bytes(take(4), "little"))
                if not functions:
                    continue
                found_main |= item == main
                # A packed Function starts with Generics.parameter_count.
                if not payload or (payload[0] == 255 and len(payload) < 5):
                    raise ValueError("missing generic parameter count in verdict MIR")
                parameters = payload[0] if payload[0] < 255 else int.from_bytes(payload[1:5], "little")
                if name in seen:  # Exclude ambiguous MIR names.
                    generic.discard(name)
                elif parameters:
                    generic.add(name)
                seen.add(name)
    if not found_main:
        raise ValueError("missing main in verdict MIR")
    return generic


def library_generator(code):
    """Recognize the two disjoint AArch64 link register saves, at entry only."""
    if len(code) < 4 or len(code) % 4:
        return "quick or o3"
    words = struct.unpack_from(f"<{min(6, len(code) // 4)}I", code)
    # quick/src/emit/frame.rt save_all pushes an ordered subsequence of
    # these registers in pairs, using xzr to pad the final pair.
    saved = (19, 29, 20, 21, 30, 31)
    first, second = words[0] & 31, (words[0] >> 10) & 31
    if (words[0] & 0xFFFF83E0 == 0xA9BF03E0 and first in saved
            and second in saved[saved.index(first) + 1:]):
        return "quick"
    # o3/emit/src/rewrite.rt optionally checks the stack limit first.
    # o3/assemble/src/control.rt enter then emits sub sp,sp,#size and
    # str x30,[sp,#size-8]. Recognize only the single immediate form.
    checked = len(words) == 6 and words[1:3] == (0xEB1B013F, 0x5400004A) and words[3] >> 26 == 5
    start = 4 if checked else 0
    size = (words[start] >> 10) & 4095
    if (size and size % 16 == 0 and words[start] == 0xD10003FF | (size << 10)
            and (not checked or words[0] == 0xD10003E9 | (size << 10))
            and len(words) > start + 1 and words[start + 1] == 0xF90003FE | ((size // 8 - 1) << 10)):
        return "o3"
    return "quick or o3"


def classify(name, code, address, level, notes, generic=()):
    """Distinguish a generator change from a thunk or an inlining decision."""
    plain = name.partition("#")[0]
    reason = notes.get(name) or notes.get(plain)
    if name.endswith(".thunk"):
        return "baseline", "thunk", None
    if "::" not in name and not reason:
        return "linker", "runtime", None
    if level == "o3" and code.startswith(FRAME) and wrapper(code, address):
        return level, "shared wrapper", None
    if level != "baseline" and code.startswith(FRAME):
        # Quick declines shared generic bodies. The compiler deliberately
        # skips their OnePass notes. A specialized copy can share the name,
        # so require both the baseline entry and the absence of a note.
        if level == "quick" and not reason and "#" not in name and name in generic:
            reason = "Quick declines shared generic bodies (verdict MIR, no compiler note)"
        return "baseline", "fallback", reason or "baseline entry sequence, no compiler note"
    # In a Quick build O3 can accept an offered library function or
    # leave it to Quick. Only attribute it when the two encodings differ.
    if level == "quick" and name.partition("::")[0] in ("core", "os", "access", "heap", "global", "alloc", "std"):
        return library_generator(code), "function", None
    return level, "function", None


def first_quick(receipt):
    """A Quick retry can change generators even with nonempty transformed MIR."""
    return (receipt["level"] == "quick" and receipt.get("attempt") == 1
            and receipt.get("retries") == []
            and not any(note.startswith("the specialized program failed")
                        for note in receipt["fallbacks"]))


def function_report(image, binary, receipt, strict, mir=None):
    """Read the exact pre-link image recorded for this signed output."""
    if receipt["level"] == "quick" and not first_quick(receipt):
        raise ValueError("cannot attribute functions after a Quick retry")
    sys.path.insert(0, str(MAC))
    import validate
    for key, path in (("image", image), ("output", binary)):
        with path.open("rb") as stream:
            if hashlib.file_digest(stream, "sha256").hexdigest() != receipt["inputs"][key]:
                raise ValueError(f"{key} does not match the compiler record")
    subprocess.run(["/usr/bin/codesign", "--verify", "--strict", binary], check=True)
    generic = set()
    if mir is not None:
        content = mir.read_bytes()
        if hashlib.sha256(content).hexdigest() != receipt["inputs"]["verdict.mir"]:
            raise ValueError("verdict MIR does not match the compiler record")
        generic = generic_functions(content)
    data = image.read_bytes()
    notes = {m[1]: m[2] for line in receipt["fallbacks"] if (m := LEFT.fullmatch(line))}
    rows = []
    for name, address, size, offset in validate._functions(data):
        generator, role, reason = classify(name, data[offset:offset+size], address, receipt["level"], notes, generic)
        if strict and role == "fallback":
            raise ValueError(f"--strict: {name} used baseline: {reason}")
        rows.append(dict(name=name, address=address, size=size, generator=generator, role=role, reason=reason))
    if not rows:
        raise ValueError("the compiler image has no named functions")
    return sorted(rows, key=lambda row: row["address"])


def selection(crates, overrides):
    """The optimized object formats record versions of bodies they copied."""
    levels = dict.fromkeys((name for name, _, _ in crates), "o3")
    seen = set()
    for arg in overrides:
        name, _, level = arg.partition("=")
        if name not in levels or name in seen or level not in NATIVE:
            raise ValueError(f"choose each crate once as NAME=baseline, NAME=quick or NAME=o3, got {arg!r}")
        levels[name] = level
        seen.add(name)
    if len(set(levels.values())) < 2:
        raise ValueError("mixed needs two levels, for example --crate app=baseline with O3 dependencies")
    for name, _, deps in crates:
        for dep in deps:
            if levels[name] != "baseline" and levels[dep] == "baseline":
                raise ValueError(f"{name} needs versioned bodies from {dep}, use Quick or O3 for {dep}")
    return levels


def mixed(kit, source, overrides, work, binary):
    # Reuse the installed driver's manifest reader and the installed shim.
    sys.path.insert(0, str(kit / "share/rattle/host"))
    import build
    import cross
    crates = build.roots(source)
    levels = selection(crates, overrides)
    libraries = ",".join(n for n, _, _ in crates if n in cross.LIBRARY)

    def compiler(step, name, output, *args):
        subprocess.run([kit / "bin/rattle-host", step, "--threads", "2", "--crate-name", name,
                        "--library-crates", libraries, "--output", output, *args],
                       cwd=work, check=True, stdout=sys.stderr)

    objects, below = [], {}
    for name, root, deps in crates:
        flags = [word for dep in deps for word in
                 ("--interface", dep + ".interface", "--codegen-interface", dep + ".rtc")]
        compiler("interface", name, name + ".interface", *flags, "--codegen-output", name + ".rtc", root)
        below[name] = list(dict.fromkeys(d for dep in deps for d in [*below[dep], dep]))
        level = levels[name]
        obj = name + ".object"
        if level == "baseline":
            compiler("object", name, obj, "--baseline", *flags, root)
        else:
            compiler("bodies", name, name + ".bodies", *flags, "--export-output", name + ".rtg", root)
            ext = ".rtg" if level == "quick" else ".bodies"
            opts = [] if level == "quick" else ["-O3", "--no-fallback"]
            compiler("object", name, obj, "--notes", *opts, name + ".bodies",
                     *(d + ext for d in reversed(below[name])))
        objects.append(obj)
    image = work / "image.s"
    compiler("link", crates[-1][0], image, "--unproved", "--target", "aarch64-macos", *objects)
    cross.check_image(image)
    subprocess.run(["/bin/sh", cross.LINK, image, binary], cwd=work, check=True, stdout=sys.stderr)
    return levels


def llvm(source, work, binary):
    sys.path.insert(0, str(MAC / "llvm"))
    import lower
    if source.suffix != ".rt" or source.stat().st_size > 32768:
        raise ValueError("LLVM takes a single .rt evaluate(u32) function up to 32 KiB")
    ir = lower.Lower(source.read_text(encoding="ascii")).lower()
    clang = ["/usr/bin/xcrun", "clang", "-arch", "arm64", "-O3"]
    obj = work / "evaluate.o"
    subprocess.run([*clang, "-Wno-override-module", "-x", "ir", "-c", "-", "-o", obj],
                   input=ir.encode("ascii"), check=True)
    subprocess.run([*clang, "-std=c11", MAC / "llvm/main.c", obj, "-o", binary], check=True)


def run(args):
    if len(args.generator) > 1:
        raise ValueError("choose a single generator or use mixed with --crate")
    level = args.generator[0] if args.generator else "baseline"
    if args.replay_generation and (level != "quick" or args.unproved):
        raise ValueError("--replay-generation needs a checked Quick build")
    if args.replay_generation:
        args.functions = True
    if args.strict and level not in ("quick", "o3"):
        raise ValueError("--strict needs a checked Quick or O3 build")
    if (args.functions or args.strict) and (args.unproved or level not in NATIVE):
        raise ValueError("function reporting needs a checked native build")
    if not args.unproved and level in ("mixed", "llvm"):
        raise ValueError(f"{level} has no proof path, add --unproved to request it explicitly")
    if args.unproved and level == "o3":
        raise ValueError("use checked O3 or choose an explicitly unproved mixed build")
    if args.crate and level != "mixed":
        raise ValueError("--crate needs --generator mixed")
    source = args.source.resolve(strict=True)
    if source.suffix not in (".rt", ".crates") or not source.is_file():
        raise ValueError("expected a .rt file or .crates project")
    if os.path.lexists(args.output):
        raise ValueError("choose a new output file")
    if platform.system() != "Darwin" or platform.machine() != "arm64" or int(platform.mac_ver()[0].split(".")[0]) < 26:
        raise ValueError("use Apple Silicon on macOS 26 or newer")
    args.kit = args.kit.resolve(strict=True)
    if not (args.kit / "bin/rattle-mac").is_file():
        raise ValueError("use the installed mode command or supply --kit with the Mac kit directory")
    if (args.kit / "tools/python3").is_file():
        os.environ["PATH"] = str(args.kit / "tools") + os.pathsep + os.environ.get("PATH", os.defpath)
    os.environ.update(RATTLE_LINKER="apple", MACOSX_DEPLOYMENT_TARGET="26.0", RATTLE_MACOS_MIN="26.0")
    info = {"generator": level, "target": "arm64-apple-macos26.0", "linker": "Apple clang / ld",
            "proof": "none", "mac_process_proved": False}
    with tempfile.TemporaryDirectory(dir=args.output.absolute().parent) as tmp:
        work = Path(tmp).resolve()
        binary = work / "app"
        if level == "mixed":
            info["crates"] = mixed(args.kit, source, args.crate, work, binary)
        elif level == "llvm":
            llvm(source, work, binary)
            info["subset"] = "evaluate(u32) via LLVM O3 and C main"
        else:
            record = work / "receipt.json"
            flags = ["--unproved"] if args.unproved else []
            if not args.unproved or level == "baseline":
                flags += ["--record", record]
            mir = None
            if args.functions or args.strict:
                image = work / "image.elf"
                flags += ["--keep-image", image]
                if level == "quick":
                    mir = work / "verdict.mir"
                    flags += ["--keep-mir", mir]
            if args.strict:
                flags += ["--no-fallback"]
            if level == "quick" and not args.unproved:
                flags.append("--prove")
            if args.replay_generation:
                sys.path.insert(0, str(MAC / "modes"))
                import replay
                receipt, info["replay"] = replay.checked(
                    args.kit, args.replay_generation.resolve(strict=True), source, work, binary, args.strict)
            else:
                subprocess.run([args.kit / "bin/rattle-mac", source, "-o", binary, *NATIVE[level], *flags],
                               check=True, stdout=sys.stderr)
                if not args.unproved:
                    receipt = json.loads(record.read_text())
            if not args.unproved:
                if receipt["level"] != level or receipt["writer"] != "rattle-native":
                    raise ValueError("unexpected generator or linker in the build record")
                if level == "quick" and not first_quick(receipt):
                    # Kits before this change also printed the requested level's
                    # conditional theorem in their record after a change of generator.
                    info.update(requested=level, generator="unconfirmed")
                    receipt["coverage"] = "No generator theorem is reported after a Quick retry."
                info.update(linker=receipt["writer"], proof=receipt["verified"], record=receipt)
                if args.functions or args.strict:
                    rows = function_report(image, binary, receipt, args.strict, mir)
                    info.update(functions=rows, strict=args.strict, signature_verified=True,
                                attribution="pre-link ELF symbols, generator entry patterns and compiler notes"
                                + (", verdict MIR generics" if mir else ""))
                    if args.replay_generation:
                        replay.apply(rows, info["replay"]["log"])
                        info["attribution"] += ", matching backend replay"
            elif level == "baseline":
                receipt = json.loads(record.read_text())
                info.update(linker=receipt["writer"], record=receipt)
        with binary.open("rb") as stream:
            info["sha256"] = hashlib.file_digest(stream, "sha256").hexdigest()
        os.link(binary, args.output)
    return info


if __name__ == "__main__":
    cli = argparse.ArgumentParser(prog="rattle-mac mode", description=__doc__, allow_abbrev=False)
    cli.set_defaults(replay_generation=None)
    if (MAC / "package/dev/rattle-mac").is_file():
        cli.add_argument("--replay-generation", type=Path,
                         help="checked Quick with logged replay using a trusted release generation")
        cli.add_argument("--kit", type=Path, default=KIT, help="installed kit for a source checkout")
    else:
        cli.set_defaults(kit=KIT)
    cli.add_argument("source", type=Path)
    cli.add_argument("-o", "--output", type=Path, required=True)
    cli.add_argument("-g", "--generator", choices=[*NATIVE, "llvm", "mixed"], action="append", default=[],
                     help="checked baseline by default. LLVM accepts one evaluate(u32) function")
    cli.add_argument("--crate", action="append", default=[], metavar="NAME=LEVEL",
                     help="mixed only. Other crates use O3. Repeat to select more crates")
    cli.add_argument("--functions", action="store_true", help="include generator attribution and fallback reasons")
    cli.add_argument("--strict", action="store_true", help="require no fallback in checked Quick or O3 and list functions")
    cli.add_argument("--unproved", action="store_true", help="skip the MIR verdict. Required for LLVM and mixed")
    sys.path.insert(0, str(MAC))
    import cross
    cross.end_children_with_me()
    try:
        print(json.dumps(run(cli.parse_args()), sort_keys=True))
    except (OSError, ValueError, KeyError) as error:
        cli.error(str(error))
    except subprocess.CalledProcessError as error:
        cli.exit(1, f"rattle-mac mode: {Path(error.cmd[0]).name} exited with {error.returncode}\n")
