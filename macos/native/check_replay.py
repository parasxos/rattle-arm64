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
RELAY = MAC / "observe/service"


def controls(kit, work, project=PROJECT):
    driver = kit / "bin/rattle-mac"
    record, program = work / "record.json", work / "app"
    original = (project / "record.json").read_bytes()
    if record.read_bytes() != original:
        raise ValueError("the application record differs from the checked fixture")
    files = ["--mir", work / "app.mir", "--image", work / "image.elf"]
    receipt = work / "replay.json"
    subprocess.run([driver, "replay", record, program, *files, "-o", receipt,
                    "--expect", hashlib.sha256(original).hexdigest()], check=True)
    evidence = json.loads(receipt.read_bytes())["replay"]
    gates = evidence["gate_coverage"]
    words, calls = (13412, 24) if project == RELAY else (9628, 22)
    if (gates["guest_words"], gates["static_svc_sites"], len(gates["site_stub_pairs"]),
            gates["_rat_gate"], gates["_rat_key_offset"]) != (words, calls, calls, "0x100005404", "0x10000c558"):
        raise ValueError("unexpected gate coverage")
    expected = (RELAY / "receipt.json").read_bytes() if project == RELAY else receipt.read_bytes()
    result = subprocess.check_output([driver, "replay", receipt, program, *files,
                                      "--expect", hashlib.sha256(expected).hexdigest()])
    if result != receipt.read_bytes():
        raise ValueError("replaying the extended record changed it")
    print(f"Replayed {words:,} guest words and {calls} static calls.", evidence["first_missing_link"])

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
    claim = json.loads(receipt.read_bytes())
    claim["replay"]["gate_coverage"]["site_stub_pairs"][0][1] = "0x0"
    forged.write_text(json.dumps(claim))
    refused("recorded replay differs from fresh checks", forged)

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
    parser.add_argument("--relay", action="store_true", help="match the UDP relay's installed receipt")
    args = parser.parse_args()
    project = RELAY if args.relay else PROJECT
    with tempfile.TemporaryDirectory() as tmp:
        work = Path(tmp).resolve()
        kit = preview.preview(args.kit, work / "kit")
        env = dict(os.environ, RATTLE_PROOF_CACHE=str(work / "cache"),
                   PATH=f"{kit}/tools:{os.environ['PATH']}")
        subprocess.run([kit / "bin/rattle-mac", project / "app.crates", "-o", work / "app",
                        "--record", work / "record.json", "--keep-mir", work / "app.mir",
                        "--keep-image", work / "image.elf"], env=env, check=True)
        controls(kit, work, project)


if __name__ == "__main__":
    main()
