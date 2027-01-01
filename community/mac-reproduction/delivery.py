#!/usr/bin/env python3
# SPDX-License-Identifier: Apache-2.0
"""Compare the release records and a local kit without running its programs."""
import argparse
import json
from pathlib import Path
import re
import sys

sys.path.insert(0, str(Path(__file__).resolve().parent))
from check import COMMIT, HERE, digest, require

RECORD = HERE / "0.4.2-delivery.json"


def payload(prefix):
    require((prefix / "SOURCE").read_text().strip() == COMMIT, "Different kit source")
    return {f.relative_to(prefix).as_posix(): digest(f)
            for directory in ("bin", "lib", "share/rattle/host")
            for f in sorted((prefix / directory).iterdir()) if f.is_file()}


def compiler_chain(out):
    pins = json.loads((HERE / "0.4.2.json").read_text())["recipe_inputs_sha256"]
    seed = pins["kit/bin/rattle-host"]
    generations = []
    for name in ("gen", "gen2"):
        root = out / name
        info = json.loads((root / "generation.json").read_text())
        require(info["seed_sha256"] == seed and info["status"] == "complete", f"Wrong seed or status in {name}")
        require(info["manifest_sha256"] == pins["bundle/SHA256SUMS"], "Unexpected source manifest")
        seed = digest(root / "rattle")
        require(seed == info["outputs"]["rattle"], "Generation executable mismatch")
        if generations:
            require(info["tools"] == tools, "Different generation tools")
        tools = info["tools"]
        generations.append(dict(seed=info["seed_sha256"], output=seed, receipt=digest(root / "generation.json")))
    return tools, generations


def differences(actual, expected):
    return [name for name in sorted(actual.keys() | expected.keys())
            if actual.get(name) != expected.get(name)]


def compare_rebuild(out, record):
    """Compare a fresh build before adding the separately generated proof records."""
    require((out / "commit").read_text().strip() == COMMIT, "Different rebuild commit")
    tools, chain = compiler_chain(out)
    require(tools == record["generation_tools"], "Different compiler tools")
    require(chain == record["generations"], "Different compiler outputs or receipts")
    print("Both compiler generations and receipts match.")
    resources = dict(record["resources"])
    del resources["rattle-proofs-0.4.2.tar.xz"]
    require(len(resources) == 6, "Expected six archives in the build")
    files = payload(out / "prefix")
    parts = {name: digest(out / "files" / name) for name in resources}
    bad = []
    for label, actual, expected in (("Kit", files, record["installed"]),
                                    ("Archives", parts, resources)):
        changed = differences(actual, expected)
        count = len(set(actual) | set(expected))
        print(f"{label}: {count - len(changed)} of {count} match")
        for name in changed:
            print(f"  {name}  {actual.get(name, 'missing')}  expected {expected.get(name, 'absent')}")
        bad.extend(changed)
    print("The separate proof archive is outside this comparison.")
    require(not bad, "Rebuild differs from the release")


def release(out, proofs, formula):
    """Read the retained outputs of build_release.py and the separate proof archive."""
    require((out / "commit").read_text().strip() == COMMIT, "Different release commit")
    tap = json.loads((HERE.parent / "mac-comparison/pins.json").read_text())["ours"]
    require(tap["source"] == COMMIT and digest(formula) == tap["sha256"], "Unexpected formula")
    entries = re.findall(r'^\s*url "[^"]+/([^/"]+)"\n\s*version "0\.4\.2"\n\s*sha256 "([a-f0-9]{64})"',
                         formula.read_text(), re.M)
    require(len(entries) == len(dict(entries)) == 7, "Expected seven distinct formula resources")
    for name, sha in entries:
        path = proofs if name == "rattle-proofs-0.4.2.tar.xz" else out / "files" / name
        require(digest(path) == sha, f"Archive mismatch: {name}")
    tools, generations = compiler_chain(out)
    return dict(source=COMMIT, formula=tap["formula"], resources=dict(entries),
                generation_tools=tools, generations=generations, installed=payload(out / "prefix"))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("prefix", type=Path, help="installed 0.4.2 libexec")
    parser.add_argument("--sdk", type=Path, help="compare this SDKSettings.json with the generation record")
    parser.add_argument("--release", nargs=3, type=Path, metavar=("OUT", "PROOFS", "FORMULA"))
    parser.add_argument("--rebuild", type=Path, metavar="OUT",
                        help="also check a separate build_release.py output without the proof archive")
    args = parser.parse_args()
    record = json.loads(RECORD.read_text())
    require(record["source"] == COMMIT, "Unexpected record source")
    if args.release:
        require(release(*args.release) == record, "Release record differs")
        print("Both generation records, seven formula resources and the staged files match.")
    if args.sdk:
        require(digest(args.sdk / "SDKSettings.json") == record["generation_tools"]["sdk_sha256"],
                "SDK settings differ from the recorded compiler generations")
        print("SDK settings match the compiler generation record.")
    kit = payload(args.prefix)
    changed = differences(kit, record["installed"])
    require(not changed, "Kit mismatch: " + ", ".join(changed))
    print(f"{len(kit)} installed files match the staging record.")
    if args.rebuild:
        compare_rebuild(args.rebuild, record)
    else:
        print("No separate rebuild compared.")


if __name__ == "__main__":
    try:
        main()
    except (OSError, ValueError, KeyError) as error:
        raise SystemExit(f"delivery: {error}")
