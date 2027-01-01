#!/usr/bin/env python3
# SPDX-License-Identifier: Apache-2.0
"""Compare selected tool files with one candidate for a Mac 0.4.2 rebuild."""
import argparse
import json
import os
from pathlib import Path
import platform
import shutil
import subprocess
import sys

sys.path.insert(0, str(Path(__file__).resolve().parent))
from check import COMMIT, HERE, digest, require


def output(*args):
    return subprocess.check_output(args, text=True, timeout=30).strip()


def command(name):
    path = shutil.which(name)
    require(path, f"Missing executable: {name}")
    return Path(path).resolve(strict=True)


def rust_tools():
    # A rustup proxy can switch toolchains in antt/ because it has rust-toolchain.toml.
    paths = {}
    for name in ("rustc", "rustdoc", "cargo"):
        path = command(name)
        rustup = path.with_name("rustup")
        if rustup.exists() and path.samefile(rustup):
            channel = os.environ.get("RUSTUP_TOOLCHAIN")
            require(channel, "For rustup proxies set RUSTUP_TOOLCHAIN or pass --rust with a direct bin directory")
            path = command(output(rustup, "which", "--toolchain", channel, name))
        paths[name] = path

    root = Path(output(paths["rustc"], "--print", "sysroot"))
    for name, path in paths.items():
        require(path.samefile(root / "bin" / name), f"{name} outside the selected Rust toolchain")

    # Homebrew's small rustc executable loads the compiler and LLVM separately.
    linked = output("xcrun", "otool", "-arch", "arm64", "-L", paths["rustc"])
    for line in linked.splitlines()[1:]:
        dep = Path(line.strip().split(" (compatibility version", 1)[0])
        if dep.name.startswith(("librustc_driver-", "libLLVM")) and dep.suffix == ".dylib":
            if dep.parent == Path("@rpath"):
                dep = root / "lib" / dep.name
            require(dep.is_absolute(), f"Unexpected Rust library reference: {dep}")
            paths[dep.name] = dep
    return paths


def fingerprint():
    require((platform.system(), platform.machine()) == ("Darwin", "arm64"), "Use Apple Silicon")
    require(platform.python_version() == "3.15.2", "Run with Python 3.15.2")
    from ctypes.util import dllist
    python = Path(sys.base_prefix)
    paths = {
        "python": Path(sys.executable),
        "Python.app": python / "Resources/Python.app/Contents/MacOS/Python",
        "Python.framework": python / "Python",
        "xcrun": Path("/usr/bin/xcrun"),
        "codesign": Path("/usr/bin/codesign"),
    }
    loaded = {Path(p).resolve() for p in dllist() if Path(p).name == "Python"}
    for name in ("Python.app", "Python.framework"):
        require(paths[name].resolve() in loaded, f"Expected the framework build of Python: {name}")
    for name in ("xcrun", "codesign"):
        require(command(name).samefile(paths[name]), f"PATH shadows {paths[name]}")
    paths.update(rust_tools())
    for name in ("clang", "ld", "nm", "otool", "lipo"):
        paths[name] = command(output("xcrun", "--find", name))
    resources = Path(output("xcrun", "clang", "--print-resource-dir"))
    paths["libclang_rt.osx.a"] = resources / "lib/darwin/libclang_rt.osx.a"
    for name, path in paths.items():
        require(path.is_file(), f"Missing tool file: {name}")
    return {"candidate_for": COMMIT, "sha256": {name: digest(path) for name, path in sorted(paths.items())}}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--rust", type=Path, help="Prepend the release recipe's --rust directory to PATH")
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--print", action="store_true", help="Print the local fingerprint instead of comparing")
    mode.add_argument("--manifest", type=Path, default=HERE / "toolchain.json")
    args = parser.parse_args()
    if args.rust:
        os.environ["PATH"] = str(args.rust.resolve(strict=True)) + os.pathsep + os.environ["PATH"]
    os.environ["RUSTUP_AUTO_INSTALL"] = "0"
    actual = fingerprint()
    if args.print:
        print(json.dumps(actual, indent=2))
        return
    record = json.loads(args.manifest.read_text())
    require(isinstance(record, dict) and record.get("candidate_for") == COMMIT, "Unexpected candidate source")
    expected, found = record.get("sha256"), actual["sha256"]
    require(isinstance(expected, dict), "Expected a map of tool digests")
    different = [name for name in sorted(expected.keys() | found.keys())
                 if name not in expected or name not in found or expected[name] != found[name]]
    require(not different, "Candidate differs in " + ", ".join(different))
    print(f"{len(found)} candidate tool files match. No binaries rebuilt.")


if __name__ == "__main__":
    try:
        main()
    except (OSError, ValueError, KeyError, subprocess.SubprocessError) as error:
        raise SystemExit(f"toolchain: {error}")
