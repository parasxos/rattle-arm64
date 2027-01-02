#!/usr/bin/env python3
"""Build a program with an explicit choice of atomics, for ARM64 Linux or macOS.

    python3 -B linux-arm64/atomics/build.py --kit KIT --unproved app.rt -o app
        [--target aarch64-linux|aarch64-macos] [--atomics lse|llsc] [--level dev|baseline|O3]

`lse` (the default) is the compiler's own output, byte for byte: ARMv8.1 atomics. `llsc` is for
ARMv8.0 processors: load-exclusive and store-exclusive loops. It is an unproved build mode. KIT is the
installed Mac package's folder. With aarch64-macos, an output that ends in .s is the assembly; any
other is linked on this Mac.
"""
import argparse, os, subprocess, sys, tempfile
from pathlib import Path

import llsc

HERE = Path(__file__).resolve().parent
LINK = HERE.parent.parent / "rattle/compiler/backend/aarch64/macos/link.sh"
TARGETS = ("aarch64-linux", "aarch64-macos")
LIBRARY = (("core", ""), ("os", "core"), ("access", "core,os"), ("heap", "core,os,access"),
           ("global", "core,heap"), ("alloc", "core,access,global"),
           ("std", "core,os,access,global,alloc,heap"))
LEVELS = {"baseline": ["--baseline"], "dev": [], "O3": ["-O3", "--no-fallback"]}


def compile_(kit, source, output, target, level):
    compiler, sources = kit / "bin/rattle-host", kit / "share/rattle/library"
    if not compiler.is_file() or not sources.is_dir():
        raise llsc.Refused(f"{kit} has no bin/rattle-host and share/rattle/library")
    crates = [f"{name}={sources / name / 'src/lib.rt'}" + (f",{below}" if below else "")
              for name, below in LIBRARY]
    name = source.stem.replace("-", "_")
    done = subprocess.run(
        [compiler, "build", "--target", target, "--unproved", *LEVELS[level],
         "--library-crates", ",".join(n for n, _ in LIBRARY), "--crate-name", name,
         "--output", output, *crates, f"{name}={source},core,std"], capture_output=True, text=True)
    if done.returncode:
        raise llsc.Refused(f"rattle-host ended with {done.returncode}\n{(done.stdout + done.stderr)[-2000:]}")


def build(kit, source, output, target="aarch64-linux", atomics=None, level="dev"):
    """The number of atomics rewritten."""
    source, output = source.resolve(), output.resolve()
    with tempfile.TemporaryDirectory() as made:
        folder, count = Path(made), 0
        if target == "aarch64-linux":
            compile_(kit, source, output, target, level)
            if atomics == "llsc":
                data, count = llsc.rewrite_elf(output.read_bytes(), folder)
                output.write_bytes(data)
            return count
        text = output if output.suffix == ".s" else folder / "program.s"
        compile_(kit, source, text, target, level)
        environment = dict(os.environ)
        environment.pop("RATTLE_CFLAGS", None)
        if atomics == "llsc":
            # The function symbols come from the Linux file of the same program.
            compile_(kit, source, folder / "twin", "aarch64-linux", level)
            new, count = llsc.rewrite_mac(text.read_text(), (folder / "twin").read_bytes(), folder)
            text.write_text(new)
            # -march=armv8-a leaves LSE in for an Apple target.
            environment["RATTLE_CFLAGS"] = "-mcpu=generic"
        if text != output:
            done = subprocess.run(["sh", LINK, text, output], env=environment, capture_output=True, text=True)
            if done.returncode:
                raise llsc.Refused(f"link.sh ended with {done.returncode}\n{done.stderr[-2000:]}")
        return count


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter,
                                     allow_abbrev=False)
    parser.add_argument("source", type=Path, help="the root file of a crate that uses std")
    parser.add_argument("-o", "--output", type=Path, required=True)
    parser.add_argument("--kit", type=Path, required=True)
    parser.add_argument("--target", choices=TARGETS, default="aarch64-linux")
    parser.add_argument("--atomics", choices=("lse", "llsc"), default="lse")
    parser.add_argument("--level", choices=LEVELS, default="dev")
    parser.add_argument("--unproved", action="store_true", help="required: no proof is checked")
    args = parser.parse_args(argv)
    if not args.unproved:
        if args.atomics == "llsc":
            sys.exit("error: --atomics llsc is an unproved build mode. The processor model has no ldxr or stxr, "
                     "so no theorem can cover the program. Add --unproved to accept that.")
        sys.exit("error: this tool checks no proof; add --unproved, or build a proved program with `rattle verdict`")
    try:
        build(args.kit, args.source, args.output, args.target, args.atomics, args.level)
    except llsc.Refused as error:
        sys.exit(f"error: {error}")


if __name__ == "__main__":
    main()
