#!/usr/bin/env python3
# SPDX-License-Identifier: Apache-2.0
"""Choose a generator for a trusted Mac project. Print one JSON receipt on success."""
import argparse
import hashlib
import json
import os
from pathlib import Path
import platform
import subprocess
import sys
import tempfile

MAC = Path(__file__).resolve().parents[1]
KIT = MAC.parents[2]
NATIVE = {"baseline": [], "quick": ["--quick"], "o3": ["--o3"]}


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
            if level == "quick" and not args.unproved:
                flags.append("--prove")
            subprocess.run([args.kit / "bin/rattle-mac", source, "-o", binary, *NATIVE[level], *flags],
                           check=True, stdout=sys.stderr)
            if not args.unproved:
                receipt = json.loads(record.read_text())
                if receipt["level"] != level or receipt["writer"] != "rattle-native":
                    raise ValueError("unexpected generator or linker in the build record")
                info.update(linker=receipt["writer"], proof=receipt["verified"], record=receipt)
            elif level == "baseline":
                receipt = json.loads(record.read_text())
                info.update(linker=receipt["writer"], record=receipt)
        with binary.open("rb") as stream:
            info["sha256"] = hashlib.file_digest(stream, "sha256").hexdigest()
        os.link(binary, args.output)
    return info


if __name__ == "__main__":
    cli = argparse.ArgumentParser(prog="rattle-mac mode", description=__doc__, allow_abbrev=False)
    if (MAC / "package/dev/rattle-mac").is_file():
        cli.add_argument("--kit", type=Path, default=KIT, help="installed kit for a source checkout")
    else:
        cli.set_defaults(kit=KIT)
    cli.add_argument("source", type=Path)
    cli.add_argument("-o", "--output", type=Path, required=True)
    cli.add_argument("-g", "--generator", choices=[*NATIVE, "llvm", "mixed"], action="append", default=[],
                     help="checked baseline by default. LLVM accepts one evaluate(u32) function")
    cli.add_argument("--crate", action="append", default=[], metavar="NAME=LEVEL",
                     help="mixed only. Other crates use O3. Repeat to select more crates")
    cli.add_argument("--unproved", action="store_true", help="skip the MIR verdict. Required for LLVM and mixed")
    try:
        print(json.dumps(run(cli.parse_args()), sort_keys=True))
    except (OSError, ValueError, KeyError) as error:
        cli.error(str(error))
    except subprocess.CalledProcessError as error:
        cli.exit(1, f"rattle-mac mode: {Path(error.cmd[0]).name} exited with {error.returncode}\n")
