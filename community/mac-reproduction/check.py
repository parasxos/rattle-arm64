#!/usr/bin/env python3
# SPDX-License-Identifier: Apache-2.0
"""Check the frozen Mac release recipe without executing tagged code."""
import argparse
import ast
import hashlib
import json
from pathlib import Path
import subprocess
import sys

HERE = Path(__file__).resolve().parent
TAG = "refs/tags/v0.4.2"
COMMIT = "5682cfff3f6e0c4182c35f7bc048be98712c1c17"
RECIPE = "macos/package/dev/build_release.py"


def git(*args):
    return subprocess.check_output(["git", *args], cwd=HERE)


def require(condition, message):
    if not condition:
        raise SystemExit(message)


def expected():
    require(git("rev-parse", TAG + "^{commit}").decode().strip() == COMMIT,
            "The release tag must resolve to " + COMMIT)
    recipe = git("show", COMMIT + ":" + RECIPE)
    pins, = [ast.literal_eval(node.value) for node in ast.parse(recipe).body
             if isinstance(node, ast.Assign) and isinstance(node.targets[0], ast.Name)
             and node.targets[0].id == "PINS"]
    tools = git("show", COMMIT + ":macos/package/dev/host/compile.py")
    require(b'version.startswith(name + " 1.100.1 ")' in tools, "Check the Rust tool requirement")
    roots = ("rattle", "rattle/compiler/backend/aarch64/macos", "macos", "antt", "x86-model")
    return {
        "source": COMMIT,
        "trees": {p: git("rev-parse", COMMIT + ":" + p).decode().strip() for p in roots},
        "sha256": {p: hashlib.sha256(git("show", COMMIT + ":" + p)).hexdigest()
                   for p in (RECIPE, "antt/Cargo.lock")},
        "recipe_inputs_sha256": pins,
        "rustc_rustdoc_cargo": "1.100.1",
        "release_xcode_build": None,
        "release_sdk_build": None,
        "trial_host_only": {"xcode": "27.3", "xcode_build": "27C47",
                            "sdk": "27.3", "sdk_build": "26C57"},
    }


def digest(path):
    if path.is_file():
        value = hashlib.sha256()
        with path.open("rb") as stream:
            while block := stream.read(1024 * 1024):
                value.update(block)
        return value.hexdigest()
    require(path.is_dir(), f"Missing input {path}")
    # Same relative names, order and line endings as build_release.py.
    files = sorted((p.relative_to(path).as_posix(), p) for p in path.rglob("*") if p.is_file())
    lines = "".join(f"{digest(p)}  {name}\n" for name, p in files)
    return hashlib.sha256(lines.encode()).hexdigest()


def check_inputs(root, pins):
    for name, pin in pins.items():
        require(digest(root / name) == pin, f"Input differs from recipe: {name}")


def check_host(trial, rust):
    def output(*args):
        return subprocess.check_output(args, text=True).strip()
    require(output("uname", "-m") == "arm64", "Use an arm64 shell")
    require(output("xcodebuild", "-version").splitlines() ==
            ["Xcode " + trial["xcode"], "Build version " + trial["xcode_build"]],
            "Trial Xcode version or build differs")
    for option, field in (("--show-sdk-version", "sdk"), ("--show-sdk-build-version", "sdk_build")):
        require(output("xcrun", "--sdk", "macosx", option) == trial[field],
                "Trial SDK differs in " + field)
    for tool in ("rustc", "rustdoc", "cargo"):
        require(output(tool, "--version").startswith(tool + " " + rust + " "),
                "Expected " + tool + " " + rust)


def check_generation_tools():
    """Compare the settings selected by the actual compiler recipe to both receipts."""
    tools = json.loads((HERE / "0.4.2-delivery.json").read_text())
    require(tools["source"] == COMMIT, "Unexpected delivery record source")
    # Use the working tree, only when its tool selection matches the release.
    mac = HERE.parents[1] / "macos"
    for name in ("hosted/generations.py", "macho.py"):
        require((mac / name).read_bytes() == git("show", COMMIT + ":macos/" + name),
                f"Tool selection has changed in macos/{name}. Use the matching revision.")
    sys.path.insert(0, str(mac / "hosted"))
    import generations
    try:
        actual = generations.toolchain()
    except (OSError, ValueError, TypeError, subprocess.SubprocessError) as error:
        raise SystemExit(f"Could not identify compiler tools: {error}") from error
    expected_tools = tools["generation_tools"]
    print("Selected SDK:", generations.macho.sdk().resolve())
    different = [key for key in sorted(actual.keys() | expected_tools.keys())
                 if key not in actual or key not in expected_tools or actual[key] != expected_tools[key]]
    require(not different, "Compiler generation differs in " + ", ".join(different))
    print("All recorded compiler generation tool fields match.")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--manifest", type=Path, default=HERE / "0.4.2.json")
    parser.add_argument("--host", action="store_true", help="Also check the trial tool versions on PATH")
    parser.add_argument("--inputs", type=Path, help="Parent of kit, bundle, antt, vendor and notices")
    parser.add_argument("--generation-tools", action="store_true",
                        help="Check all tool fields recorded for the two compiler generations")
    args = parser.parse_args()
    manifest = json.loads(args.manifest.read_text())
    require(manifest == expected(), "Manifest differs from the frozen recipe")
    print("Release tag, source trees, Cargo lock and recipe pins match.")
    if args.inputs:
        check_inputs(args.inputs, manifest["recipe_inputs_sha256"])
        print("All seven local recipe inputs match.")
    if args.host:
        check_host(manifest["trial_host_only"], manifest["rustc_rustdoc_cargo"])
        print("Trial tool versions match.")
    if args.generation_tools:
        check_generation_tools()
    print("Release Xcode and SDK builds are unknown. No binaries rebuilt.")
