#!/usr/bin/env python3
# SPDX-License-Identifier: Apache-2.0
"""Check the native signature layer of a local 0.4.2 or 0.4.3 Homebrew installation offline."""
import argparse
import hashlib
import json
import os
from pathlib import Path
import platform
import stat
import sys

sys.path.insert(0, str(Path(__file__).resolve().parent))
import darwin_signatures
from delivery import COMMIT, RECORD, digest

SOURCE_043 = "0a3e4cdcfb40fb52dc8281f6078f86300806147a"
# Pin the records themselves so dropping an entry cannot shrink the check.
RECORDS = {
    COMMIT: (RECORD, "abafac7343eb6c3fab84e6a581356ed882a4d5a38ea98973269f3756ff8467db"),
    SOURCE_043: (RECORD.with_name("0.4.3-commands.json"),
                 "93d58688bb835689eb3354bae7065cec77c505720387bae7f2c5e2e258529ed1"),
}

# These names check completeness. File headers, including in subdirectories
# and files without execute permissions, determine what actually gets checked.
NATIVE = {
    "libexec/bin/" + name for name in ("antt-core", "rattle-bootstrap", "rattle-host", "rattle-native")
} | {"libexec/share/rattle/host/rattle-emit", "libexec/share/rattle/host/rattle-mac-check"}
LAUNCHERS = {d + "/rattle-" + name for d in ("bin", "libexec/bin") for name in ("mac", "live", "trace")}
SCRIPTS = LAUNCHERS | {"libexec/bin/rattle-baseline"} | {
    "libexec/" + d + "/rattle/compiler/backend/aarch64/macos/link.sh" for d in ("libexec", "share/rattle")}
ALIASES = {"bin/rattle": "../libexec/bin/rattle-host",
           "bin/rattle-bootstrap": "../libexec/bin/rattle-bootstrap"}
TOOLS = {"libexec/tools/bash", "libexec/tools/python3"}
MACHO = {magic.to_bytes(4, order) for magic in (0xfeedface, 0xfeedfacf, 0xcafebabe, 0xcafebabf)
         for order in ("little", "big")}


def delivery_pins(source):
    if source not in RECORDS:
        raise ValueError("expected a 0.4.2 or 0.4.3 installation root containing libexec/SOURCE")
    path, expected = RECORDS[source]
    data = path.read_bytes()
    if hashlib.sha256(data).hexdigest() != expected:
        raise ValueError(f"changed delivery record: {path.name}")
    release = json.loads(data)
    if release["source"] != source:
        raise ValueError(f"wrong source in {path.name}")
    pins = release["installed"]
    if source == SOURCE_043:
        pins["BUILDINFO.json"] = release["buildinfo_sha256"]
    return pins


def inventory(root):
    """Walk every directory without following links or ignoring traversal errors."""
    for path in sorted(root.iterdir()):
        mode = path.lstat().st_mode
        if stat.S_ISDIR(mode):
            yield from inventory(path)
        elif stat.S_ISLNK(mode):
            yield path, "link"
        elif not stat.S_ISREG(mode):
            raise ValueError(f"unexpected file type: {path}")
        else:
            with path.open("rb") as stream:
                header = stream.read(4)
            if header in MACHO:
                kind = "native"
            elif mode & 0o111:
                kind = "script" if header.startswith(b"#!") else "unknown"
            elif path.suffix == ".pyc":
                kind = "bytecode"
            elif path.suffix == ".py" or header.startswith(b"#!"):
                kind = "interpreted"
            else:
                kind = "data"
            yield path, kind


def audit(root, team=None):
    files, links, binaries = {}, {}, {}
    groups = {name: [] for name in ("script", "interpreted", "bytecode", "unknown")}
    for path, kind in inventory(root):
        name = path.relative_to(root).as_posix()
        if kind == "link":
            links[name] = os.readlink(path)
            continue
        files[name] = path
        if kind == "native":
            before = digest(path)
            result = darwin_signatures.inspect(path, team)
            if digest(path) != before:
                raise ValueError(f"changed during verification: {name}")
            binaries[name] = dict(sha256=before, executable=bool(path.stat().st_mode & 0o111), **result)
        elif kind != "data":
            groups[kind].append(name)

    marker = files.get("libexec/SOURCE")
    source = marker.read_text().strip() if marker else ""
    different = []
    for name, expected in delivery_pins(source).items():
        key = "libexec/" + name
        if key not in files or digest(files[key]) != expected:
            different.append(key)

    scripts, aliases = SCRIPTS, ALIASES
    if source == SOURCE_043:
        scripts = scripts | {"bin/rattle", "libexec/bin/rattle"}
        aliases = {"bin/rattle-bootstrap": ALIASES["bin/rattle-bootstrap"]}
    layout = (set(binaries) == NATIVE and set(groups["script"]) == scripts
              and not groups["unknown"]
              and set(links) == set(aliases) | TOOLS
              and all(links[name] == target for name, target in aliases.items()))
    verified = bool(binaries) and all(row["status"] == 0 for row in binaries.values())
    developer_id = verified and all(row["developer_id"] for row in binaries.values())
    gate = bool(team) and layout and not different and developer_id and all(
        row["executable"] and row["hardened_runtime"] for row in binaries.values())
    return dict(source=source, macos=platform.mac_ver()[0], arch=platform.machine(),
                regular_files=len(files),
                libexec_files=sum(name.startswith("libexec/") for name in files),
                changed_or_missing_delivery_pins=different, expected_executable_layout=layout,
                native=binaries, executable_scripts=groups["script"], other_script_sources=groups["interpreted"],
                python_bytecode=groups["bytecode"], unknown_executables=groups["unknown"], links=links,
                signatures_valid=verified, required_team=team, all_match_developer_id=developer_id,
                native_signature_gate=gate, notarization="not assessed", distribution="not assessed")


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("root", type=Path, help="Homebrew installation root, above libexec")
    cli.add_argument("--team", help="expected release owner's public ten character Apple Team ID")
    args = cli.parse_args()
    try:
        report = audit(args.root.resolve(strict=True), args.team)
    except (OSError, ValueError, AttributeError) as error:
        cli.error(str(error))
    print(json.dumps(report, indent=2))
    sys.exit(0 if report["native_signature_gate"] else 1)
