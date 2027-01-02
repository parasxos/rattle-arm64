#!/usr/bin/env python3
# SPDX-License-Identifier: Apache-2.0
"""Record or compare private Mac builds. This program never establishes who ran them."""
import argparse
import json
import os
from pathlib import Path
import platform
import re
import subprocess
import sys

sys.path.insert(0, str(Path(__file__).resolve().parent))
import compare_fixed
import delivery
import toolchain
from check import COMMIT, HERE, digest, require

TAP = HERE.parent / "mac-comparison/pins.json"
SIGNED = ("bin/rattle-native", "bin/rattle-bootstrap", "bin/rattle-host",
          "bin/antt-core", "share/rattle/host/rattle-emit", "share/rattle/host/rattle-mac-check")
FIELDS = {"source", "tap", "chip", "macos", "page_bytes", "hardware_model", "arch",
          "hypervisor", "github_actions", "toolchain", "release_record_sha256",
          "compiler_generations", "stage_seconds", "ad_hoc", "installed_files",
          "sorted_file_manifest_sha256", "payload", "archives"}


def read(path):
    def unique(items):
        data = dict(items)
        require(len(items) == len(data), f"Repeated field in {path}")
        return data
    return json.loads(path.read_bytes(), object_pairs_hook=unique)


def reference():
    release = read(delivery.RECORD)
    pin = read(TAP)["ours"]
    require(pin["source"] == release["source"] == COMMIT
            and pin["formula"] == release["formula"], "Wrong release or tap")
    fixed = read(HERE / "fixed-2027-01-01.json")
    require(fixed["source"] == COMMIT, "Different frozen release")
    return release, pin, fixed


def capture(out, formula):
    release, pin, fixed = reference()
    require(digest(formula) == pin["sha256"], "Unexpected formula")
    entries = re.findall(r'^\s*url "[^"]+/([^/"]+)"\n\s*version "0\.4\.2"\n\s*sha256 "([a-f0-9]{64})"',
                         formula.read_text(), re.M)
    require(len(entries) == 7 and dict(entries) == release["resources"], "Tap resource mismatch")
    require((out / "commit").read_text().strip() == COMMIT, "Wrong build commit")
    stages = compare_fixed.steps(out, read(HERE / "rebuild-2027-01-01.json"))
    tools, chain = delivery.compiler_chain(out)
    require(tools == release["generation_tools"], "Different compiler tools")
    observed = toolchain.fingerprint()
    require(observed == read(HERE / "toolchain.json"), "Different tool binaries")
    prefix = out / "prefix"
    payload = delivery.payload(prefix)
    require(payload.keys() == release["installed"].keys(), "Different file list")
    for name in SIGNED:
        subprocess.run(["/usr/bin/codesign", "--verify", "--strict", prefix / name], check=True)
        desc = subprocess.check_output(["/usr/bin/codesign", "--display", "--verbose=2", prefix / name],
                                       text=True, stderr=subprocess.STDOUT)
        require("Signature=adhoc" in desc.splitlines(), f"Not ad hoc signed: {name}")
    require(not any(p.is_symlink() for p in prefix.rglob("*")), "Unexpected symlink")
    return dict(source=COMMIT, tap=pin, chip=toolchain.output("sysctl", "-n", "machdep.cpu.brand_string"),
                arch=platform.machine(), hypervisor=int(toolchain.output("sysctl", "-n", "kern.hv_vmm_present")),
                github_actions=os.environ.get("GITHUB_ACTIONS") == "true",
                macos=platform.mac_ver()[0], page_bytes=int(toolchain.output("sysctl", "-n", "hw.pagesize")),
                hardware_model=toolchain.output("sysctl", "-n", "hw.model"),
                toolchain=observed, release_record_sha256=digest(delivery.RECORD),
                compiler_generations=chain, stage_seconds=stages, ad_hoc=list(SIGNED),
                installed_files=sum(p.is_file() for p in prefix.rglob("*")),
                sorted_file_manifest_sha256=digest(prefix), payload=payload,
                archives={name: digest(out / "files" / name) for name in fixed["archives"]})


def validate(data):
    release, pin, fixed = reference()
    require(data.keys() == FIELDS, "Missing or unexpected receipt fields")
    require(data["arch"] == "arm64" and data["github_actions"] is False
            and type(data["hypervisor"]) is int and data["hypervisor"] == 0
            and re.fullmatch(r"(?:Mac|iMac)[A-Za-z]*[0-9]+,[0-9]+", data["hardware_model"])
            and re.fullmatch(r"Apple [A-Za-z0-9 ]+", data["chip"]),
            "Expected a native, non-hosted Apple Silicon Mac")
    require(type(data["page_bytes"]) is int and data["page_bytes"] > 0
            and re.fullmatch(r"[0-9]+(?:\.[0-9]+){1,2}", data["macos"])
            and int(data["macos"].split(".")[0]) >= 26, "Invalid page size or unsupported macOS")
    require(type(data["installed_files"]) is int and data["installed_files"] > 0,
            "Expected a positive installed file count")
    require(data["source"] == COMMIT and data["tap"] == pin, "Wrong source or tap")
    require(data["toolchain"] == read(HERE / "toolchain.json")
            and data["release_record_sha256"] == digest(delivery.RECORD),
            "Wrong tool or release record")
    require(data["ad_hoc"] == list(SIGNED), "Incomplete signature checks")
    require(data["stage_seconds"].keys() == fixed["stage_seconds"].keys()
            and all(type(n) is int and n >= 0 for n in data["stage_seconds"].values()),
            "Missing build step or time")
    for name, keys in (("payload", release["installed"]), ("archives", fixed["archives"])):
        require(data[name].keys() == keys.keys()
                and all(re.fullmatch(r"[a-f0-9]{64}", v) for v in data[name].values()),
                f"Bad {name} list")


def compare(a, b):
    validate(a)
    validate(b)
    require(a != b, "Same receipt supplied twice")
    release, _, fixed = reference()
    fixed_payload = dict(release["installed"], **fixed["different_from_distribution"])
    bad = []
    for name in ("payload", "archives"):
        bad.extend(delivery.differences(a[name], b[name]))
    for name in ("compiler_generations", "installed_files", "sorted_file_manifest_sha256"):
        if a[name] != b[name]:
            bad.append(name)
        for record in (a, b):
            if record[name] != fixed[name]:
                bad.append(name + " differs from fixed build")
    for record in (a, b):
        bad.extend(delivery.differences(record["payload"], fixed_payload))
        bad.extend(delivery.differences(record["archives"], fixed["archives"]))
    require(not bad, "Different outputs: " + ", ".join(sorted(set(bad))))
    # With matching outputs, changing only a host description leaves no
    # distinct build observation. Two identical Mac models remain eligible.
    require(a["stage_seconds"] != b["stage_seconds"],
            "All build times and outputs are identical. Check the original logs with both operators.")
    print("Both records match the fixed build. The published kit differs at bin/rattle-host.")
    print("Confirm separate physical Macs and build provenance with the operators.")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    cmd = parser.add_subparsers(dest="action", required=True)
    save = cmd.add_parser("record")
    pair = cmd.add_parser("compare")
    for name in ("out", "formula", "receipt"):
        save.add_argument(name, type=Path)
    for name in ("first", "second"):
        pair.add_argument(name, type=Path)
    args = parser.parse_args()
    if args.action == "record":
        data = capture(args.out, args.formula)
        validate(data)
        with args.receipt.open("x") as stream:
            json.dump(data, stream, indent=2, sort_keys=True)
            stream.write("\n")
        print("Saved one local build record.")
    else:
        compare(read(args.first), read(args.second))


if __name__ == "__main__":
    try:
        main()
    except (OSError, KeyError, ValueError, TypeError, AttributeError, subprocess.CalledProcessError) as error:
        raise SystemExit(f"builders: {error}")
