#!/usr/bin/env python3
# SPDX-License-Identifier: Apache-2.0
"""Repeat a trusted build record's file check with the same kit. Never run the application."""
import argparse
import hashlib
import json
from pathlib import Path
import re
import struct
import subprocess
import sys
import tempfile

HERE = Path(__file__).resolve().parent
SHARE = HERE.parents[1]
KIT = SHARE.parents[1]
sys.path[:0] = [str(HERE), str(SHARE / "arm64-evidence/wc/relax")]
import holds
import report

# The 0.4.2 preview uses a separate checkout pin. For later kits bundle.py
# sets KIT_PIN in the staged script, before packaging, never at replay time.
MANIFEST = SHARE / "community/mac-reproduction/0.4.2-delivery.json"
PIN = "abafac7343eb6c3fab84e6a581356ed882a4d5a38ea98973269f3756ff8467db"
KIT_PIN = None
TOOLS = {"compiler": "bin/rattle-host", "linker": "bin/rattle-native",
         "checker": "share/rattle/host/rattle-mac-check"}
SETTINGS = {"baseline": ["--baseline"], **report.SETTINGS}


def require(ok, reason):
    if not ok:
        raise ValueError(reason)


def digest(path):
    with path.open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def release(record):
    source = (KIT / "SOURCE").read_text().strip()
    require(re.fullmatch("[0-9a-f]{40}", source) and source == record["compiler_revision"],
            "different compiler revision")
    if KIT_PIN is None:
        raw = MANIFEST.read_bytes()
        require(hashlib.sha256(raw).hexdigest() == PIN, "release manifest changed")
        manifest = json.loads(raw)
        require(source == manifest["source"], "different compiler revision")
        pins = manifest["installed"]
        result = {"version": "0.4.2", "source": source, "manifest_sha256": PIN}
    else:
        inventory = KIT / "BUILDINFO.json"
        require(inventory.resolve() == inventory, "expected the kit's BUILDINFO.json")
        raw = inventory.read_bytes()
        require(hashlib.sha256(raw).hexdigest() == KIT_PIN, "kit inventory changed")
        info = json.loads(raw)
        require(info["format"] == 2 and info["source"] == source, "different compiler revision")
        pins = info["command_sha256"]
        result = {"version": info["version"], "source": source, "manifest_sha256": KIT_PIN,
                  "pins_from": "BUILDINFO.json pinned by this kit, no independent checkout"}
    for name, tool in TOOLS.items():
        path = KIT / tool
        require(path.resolve() == path and path.is_file() and
                digest(path) == pins[tool] == record["inputs"][name], f"{name} differs from release")
    return result


def branch(pc, word):
    require(word >> 26 == 5, "expected a direct branch")
    offset = word & 0x3ffffff
    return pc + 4 * (offset - ((offset >> 25) << 26))


def gates(image, program):
    """Check all the actual patches, including out-of-line stubs. No execution claim."""
    data = program.read_bytes()
    words, calls, segments = holds.check(image, data, native=True)
    # Check the final branches and key loads against independent symbol
    # values, not just against the same linker hints that the reader used.
    listing = subprocess.check_output(["/usr/bin/nm", "-n", program], text=True)
    names = {row[2]: int(row[0], 16) for line in listing.splitlines()
             if len(row := line.split()) == 3 and row[1] in ("T", "S", "D")}
    gate, key = names["_rat_gate"], names["_rat_key_offset"]
    loads, _, functions, _ = holds.image_of(image)
    text = segments["__RTEXT"]
    sites = []
    for first, last in functions:
        for i in range(first, last, 4):
            if holds.number(image, loads[1]["offset"] + i, 4) & 0xffe0001f != 0xd4000001:
                continue
            site = text["address"] + i
            stub = branch(site, holds.number(data, text["offset"] + i, 4))
            at = holds.offset_of(segments, stub, 40)
            code = struct.unpack_from("<10I", data, at)
            key_page = holds.adrp_page(code[2], stub + 8)
            require(code[3] & 0xffc003ff == 0xf9400231 and
                    key_page + ((code[3] >> 10) & 4095) * 8 == key, f"wrong key at {stub:#x}")
            require(branch(stub + 36, code[9]) == gate, f"wrong gate at {stub:#x}")
            sites.append([hex(site), hex(stub)])
    require(len(sites) == calls, "different number of patched system calls")
    return {"guest_words": words, "static_svc_sites": calls, "site_stub_pairs": sites,
            "_rat_gate": hex(gate), "_rat_key_offset": hex(key),
            "scope": "Branches and key loads in symbol-table functions. No gate execution or return checked."}


def scope(record):
    level = record["level"]
    require(record["file_check"] is True and record["writer"] == "rattle-native" and
            record["verified"] == "the program's MIR, under the ARM64 Linux model" and
            record["settings"] == SETTINGS[level] and
            record["compiled_by"] == " ".join(["rattle-host verdict", *SETTINGS[level]]),
            "expected a checked native build")
    assumptions = [
        "The original driver, verdict and library proof records are trusted. Replay only hashes the MIR.",
        "The release binaries implement their sources. The file reader binary was built without a proof run.",
        "The loader starts this file as modeled. The thread frame, gate, shim and operating system behave as required.",
    ]
    missing = "No proof connects the accepted MIR to the baseline image."
    if level in report.THEOREMS:
        eligibility = report.loaded(record, [])
        if eligibility.startswith("loaded program: not covered:"):
            missing = eligibility
            # A 0.4.2 record may have retained a Quick claim after falling back.
            record["coverage"] = eligibility
        elif level == "quick":
            missing = "No driver proves HasQuickForm for these bytes."
            assumptions.append(report.TRUSTED)
        else:
            missing = "The Mac passes before the optimizer have no proof of meaning preservation here."
            assumptions.extend([report.TRUSTED_O3, report.NAMED["o3"]])
    return {"active_assumptions": assumptions, "first_missing_link": missing,
            "process_theorem": "not established", "mir_verdict": "recorded only"}


def replay(record, executable, image, mir):
    evidence = scope(record)
    evidence["release"] = release(record)
    inputs = record["inputs"]
    require(digest(mir) == inputs["verdict.mir"], "verdict MIR differs from record")
    require(digest(executable) == inputs["output"], "executable differs from record")
    elf = image.read_bytes()
    require(hashlib.sha256(elf).hexdigest() == inputs["image"], "image differs from record")
    # --checked makes the pinned linker refuse unless the pinned reader
    # accepts. Requiring byte equality also covers bytes outside IsMacFile.
    with tempfile.TemporaryDirectory() as tmp:
        work = Path(tmp)
        saved, result = work / "image.elf", work / "app"
        saved.write_bytes(elf)
        subprocess.run([KIT / TOOLS["linker"], "--image", saved, "-o", result, "--checked"],
                       check=True, stdin=subprocess.DEVNULL)
        require(digest(result) == inputs["output"], "checked relink differs from executable")
        evidence["gate_coverage"] = gates(elf, result)
    evidence["checker"] = {"path": TOOLS["checker"], "sha256": inputs["checker"],
                           "result": "accepted byte-identical relink"}
    if "replay" in record:
        require(record["replay"] == evidence, "recorded replay differs from fresh checks")
    return {**record, "replay": evidence}


def main():
    sys.path.insert(0, str(SHARE))
    import cross
    cross.end_children_with_me()
    if sys.argv[1:2] == ["--modes"]:
        import compare_modes
        return compare_modes.main(sys.argv[2:])
    parser = argparse.ArgumentParser(prog="rattle-mac replay", description=__doc__, allow_abbrev=False,
                                     epilog="Use rattle-mac replay --modes --help to compare the three generators.")
    parser.add_argument("record", type=Path, help="trusted --record JSON or an extended record")
    parser.add_argument("executable", type=Path)
    parser.add_argument("--image", type=Path, required=True, help="file from --keep-image")
    parser.add_argument("--mir", type=Path, required=True, help="file from --keep-mir")
    parser.add_argument("--expect", help="require this independently trusted SHA256 of the record")
    parser.add_argument("-o", type=Path, help="write the extended JSON to a new file instead of stdout")
    args = parser.parse_args()
    try:
        raw = args.record.read_bytes()
        if args.expect is not None:
            require(hashlib.sha256(raw).hexdigest() == args.expect, "record digest differs")
        result = replay(json.loads(raw), args.executable, args.image, args.mir)
        output = json.dumps(result, indent=2, sort_keys=True) + "\n"
        if args.o:
            with args.o.open("x") as stream:
                stream.write(output)
        else:
            sys.stdout.write(output)
    except (OSError, ValueError, KeyError, TypeError, AttributeError, struct.error,
            subprocess.SubprocessError) as error:
        parser.exit(1, f"rattle-mac replay: {error}\n")


if __name__ == "__main__":
    main()
