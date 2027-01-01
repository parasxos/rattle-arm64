#!/usr/bin/env python3
# SPDX-License-Identifier: Apache-2.0
"""Inspect a top-level CRATE::FUNCTION in a checked Mac build or an existing image."""
import argparse
import hashlib
import json
from pathlib import Path
import re
import subprocess
import sys
import tempfile

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import show
import cross
import sources
import validate


def digest(path):
    with path.open('rb') as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def context(source, function, program, image, mir, record):
    """Only add a source and MIR when a trusted record identifies all four artifacts."""
    crate, leaf = function.split("::")
    roots = {name: source.parent / path for name, path, _ in cross.project(source)}
    root = roots[crate]
    data = json.loads(record.read_text())
    hashes = data["inputs"]
    artifacts = {"output": program, "image": image, "verdict.mir": mir,
                 **{"source/" + name: path for name, path in roots.items()}}
    if not isinstance(hashes, dict) or data["level"] not in ("baseline", "quick", "o3"):
        raise ValueError("invalid build record")
    if {k for k in hashes if k.startswith("source/")} != {"source/" + name for name in roots}:
        raise ValueError("source roots do not match the record")
    for key, path in artifacts.items():
        if digest(path) != hashes[key]:
            raise ValueError(f"{key} does not match the record")
    first, source_text = sources.excerpt(root, leaf)
    lines = "\n".join(f"{n:4}  {line}" for n, line in enumerate(source_text.splitlines(), first))
    run = subprocess.run(["node", HERE / "mir.mjs", mir, function], text=True, capture_output=True, timeout=30)
    if run.returncode:
        raise ValueError(f"cannot decode the verdict MIR: {run.stderr[:300].strip()}")
    if digest(root) != hashes["source/" + crate] or digest(mir) != hashes["verdict.mir"]:
        raise ValueError("source or MIR changed during inspection")
    notes = "".join(f"Fallback: {note}\n" for note in data.get("fallbacks", []))
    return (f"Build level {data['level']}\n{notes}Source {root}\n{lines}\n\n"
            f"Verdict MIR {function}\n{run.stdout}\n")


def inspect(program, function, image=None, source=None, mir=None, record=None):
    with program.open("rb") as stream:
        elf = stream.read(4) == b"\x7fELF"
    if elf:
        if image or source or mir or record:
            raise ValueError("give the Mac executable first when providing companion files")
        matches = [(addr, size) for label, addr, size in validate.symbols(program) if label == function]
        if len(matches) != 1:
            raise ValueError(f"expected exactly one linked symbol for {function}")
        return f"AArch64 ELF {function}\n" + show.instructions(program, *matches[0])
    image = image or Path(str(program) + ".elf")
    if not image.is_file():
        raise ValueError("guest symbols need the same build's --keep-image file. Supply --image FILE.")
    try:
        assembly = show.disassembly(image, program, function)
    except ValueError as error:
        if str(error).startswith("missing function:"):
            raise ValueError(f"{error}. It may have been inlined. Select a retained caller.") from error
        raise
    preface = ""
    if source:
        try:
            preface = context(source.resolve(strict=True), function, program, image,
                              mir or Path(str(program) + ".mir"), record or Path(str(program) + ".json"))
        except (OSError, KeyError, TypeError, ValueError, subprocess.SubprocessError) as error:
            print(f"Assembly only. Cannot identify the source and MIR: {error}", file=sys.stderr)
    return preface + f"AArch64 Mach-O {function}\n{assembly}"


def build(driver, source, function, level, folder):
    app = folder / "program"
    image, mir, record = (folder / ("program." + ext) for ext in ("elf", "mir", "json"))
    flags = [] if level == "baseline" else ["--" + level]
    subprocess.run([driver, source, "--prove", *flags, "-o", app, "--keep-image", image,
                    "--keep-mir", mir, "--record", record], check=True, stdin=subprocess.DEVNULL)
    return inspect(app, function, image, source, mir, record)


def main(argv, driver="rattle-mac"):
    cli = argparse.ArgumentParser(prog="rattle-trace inspect", description=__doc__)
    cli.add_argument("input", type=Path, help=".rt, .crates, Mac executable or retained ELF")
    cli.add_argument("function", help="CRATE::FUNCTION, e.g. app::main")
    cli.add_argument("--level", choices=("baseline", "quick", "o3"), help="source build only")
    cli.add_argument("--keep", type=Path, help="save a source build and its record in a new directory")
    cli.add_argument("--image", type=Path, help="existing executable's --keep-image ELF")
    cli.add_argument("--source", type=Path, help="match existing executable to file or manifest")
    cli.add_argument("--mir", type=Path, help="existing executable's --keep-mir file")
    cli.add_argument("--record", type=Path, help="existing executable's trusted --record JSON")
    args = cli.parse_args(argv)
    if not re.fullmatch(r"[a-zA-Z_]\w*::[a-zA-Z_]\w*", args.function):
        cli.error("expected CRATE::FUNCTION")
    try:
        path = args.input.resolve(strict=True)
        if path.suffix in (".rt", ".crates"):
            if args.image or args.source or args.mir or args.record:
                cli.error("give companion files only with an existing executable")
            with tempfile.TemporaryDirectory() as tmp:
                folder = Path(tmp)
                if args.keep:
                    folder = args.keep.resolve()
                    folder.mkdir(mode=0o700)
                print(build(driver, path, args.function, args.level or "baseline", folder))
        else:
            if args.level or args.keep or ((args.mir or args.record) and not args.source):
                cli.error("existing executable needs --source for a MIR view and cannot be rebuilt")
            print(inspect(path, args.function, args.image, args.source, args.mir, args.record))
    except (OSError, RuntimeError, TypeError, ValueError, subprocess.SubprocessError) as error:
        cli.exit(1, f"inspect: {error}\n")


if __name__ == "__main__":
    main(sys.argv[1:])
