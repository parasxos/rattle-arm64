#!/usr/bin/env python3
# SPDX-License-Identifier: Apache-2.0
"""Build once and exercise the installed replay command in a disposable 0.4.2 preview."""
import argparse
import hashlib
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile

MAC = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(MAC / "package/dev"))
import preview

PROJECT = MAC / "proofs/constant"


def controls(kit, work):
    driver = kit / "bin/rattle-mac"
    record, program = work / "record.json", work / "app"
    original = (PROJECT / "record.json").read_bytes()
    if record.read_bytes() != original:
        raise ValueError("the application record differs from the checked fixture")
    files = ["--mir", work / "app.mir", "--image", work / "image.elf"]
    receipt = work / "replay.json"
    subprocess.run([driver, "replay", record, program, *files, "-o", receipt,
                    "--expect", hashlib.sha256(original).hexdigest()], check=True)
    evidence = json.loads(receipt.read_bytes())["replay"]
    gates = evidence["gate_coverage"]
    if (gates["guest_words"], gates["static_svc_sites"], len(gates["site_stub_pairs"]),
            gates["_rat_gate"], gates["_rat_key_offset"]) != (9628, 22, 22, "0x100005404", "0x10000c558"):
        raise ValueError("unexpected gate coverage")
    result = subprocess.check_output([driver, "replay", receipt, program, *files])
    if result != receipt.read_bytes():
        raise ValueError("replaying the extended record changed it")
    print("Replayed 9,628 guest words and 22 static calls.", evidence["first_missing_link"])

    def refused(why, entry=record, app=program):
        result = subprocess.run([driver, "replay", entry, app, *files], capture_output=True, text=True)
        if result.returncode != 1 or result.stdout or why not in result.stderr:
            raise ValueError(f"expected refusal for {why}, got {result}")
        print(result.stderr.strip())

    changed = work / "changed"
    raw = program.read_bytes()
    changed.write_bytes(raw[:-1] + bytes([raw[-1] ^ 1]))
    refused("executable differs", app=changed)
    forged = work / "forged.json"
    claim = json.loads(original)
    claim["inputs"]["output"] = hashlib.sha256(changed.read_bytes()).hexdigest()
    forged.write_text(json.dumps(claim))
    refused("checked relink differs", forged, changed)

    # Replace even the hash in the application record, then in the kit's
    # manifest. The trust anchor has to be outside both of those files.
    name = "share/rattle/host/rattle-mac-check"
    checker = kit / name
    manifest = kit / "share/rattle/community/mac-reproduction/0.4.2-delivery.json"
    saved, listing = checker.read_bytes(), manifest.read_bytes()
    try:
        checker.write_bytes(b"#!/bin/sh\nexit 0\n")
        sha = hashlib.sha256(checker.read_bytes()).hexdigest()
        claim = json.loads(original)
        claim["inputs"]["checker"] = sha
        forged.write_text(json.dumps(claim))
        refused("checker differs from release", forged)
        pins = json.loads(listing)
        pins["installed"][name] = sha
        manifest.write_text(json.dumps(pins))
        refused("release manifest changed", forged)
    finally:
        checker.write_bytes(saved)
        manifest.write_bytes(listing)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--kit", required=True, type=Path, help="Homebrew 0.4.2 libexec")
    args = parser.parse_args()
    with tempfile.TemporaryDirectory() as tmp:
        work = Path(tmp).resolve()
        kit = preview.preview(args.kit, work / "kit")
        env = dict(os.environ, RATTLE_PROOF_CACHE=str(work / "cache"),
                   PATH=f"{kit}/tools:{os.environ['PATH']}")
        subprocess.run([kit / "bin/rattle-mac", PROJECT / "app.crates", "-o", work / "app",
                        "--record", work / "record.json", "--keep-mir", work / "app.mir",
                        "--keep-image", work / "image.elf"], env=env, check=True)
        controls(kit, work)


if __name__ == "__main__":
    main()
