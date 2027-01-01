#!/usr/bin/env python3
# SPDX-License-Identifier: Apache-2.0
"""Verify the frozen local recipe, keeping the published 0.4.2 comparison separate."""
import argparse
import hashlib
import json
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parent))
import delivery
from check import COMMIT, HERE, digest, require


def steps(out, record):
    expected = {s["step"]: s["returncode"] for s in record["tagged_steps"]}
    rows = (out / "log/steps.tsv").read_text().splitlines()
    result = {}
    for line in rows:
        stage, code, elapsed, _ = line.split("\t", 3)
        require(stage not in result, "Repeated stage: " + stage)
        require(code == f"exit {expected.get(stage)}", f"Unexpected stage or result: {stage}")
        result[stage] = int(elapsed.removesuffix(" s"))
    require(len(expected) == 20 and expected.keys() == result.keys(), "Incomplete build log")
    # The source ID probe deliberately fails before either generation.
    require("unexpected compiler ID " in (out / "log/01-source-id.log").read_text(),
            "Source ID probe failed for another reason")
    return dict(sorted(result.items()))


def compare(out):
    original = json.loads(delivery.RECORD.read_text())
    reference = json.loads((HERE / "rebuild-2027-01-01.json").read_text())
    fixed = reference["fixed_host"]
    require(reference["release"] == original["source"] == (out / "commit").read_text().strip() == COMMIT,
            "Different source revision")
    times = steps(out, reference)
    tools, chain = delivery.compiler_chain(out)
    require(tools == original["generation_tools"], "Different compiler tools")
    require(chain == original["generations"] == reference["compiler_generations"],
            "Different compiler executable or generation receipt")
    kit = out / "prefix"
    payload = delivery.payload(kit)
    changes = {name: payload.get(name) for name in delivery.differences(payload, original["installed"])}
    require(changes == fixed["payload"]["different_from_release"] and set(changes) == {"bin/rattle-host"},
            f"Different CLI or libraries from fixed recipe: {changes}")
    require(len(payload) == fixed["payload"]["kit_files"], "Unexpected number of kit files")
    require(not any(p.is_symlink() for p in kit.rglob("*")), "Unexpected symbolic link in prefix")
    count = sum(p.is_file() for p in kit.rglob("*"))
    require(count == fixed["identical_installed_files"], "Unexpected installed file count")
    inventory = digest(kit)
    require(inventory == fixed["sorted_file_manifest_sha256"], "Installed file contents differ")
    archives = fixed["payload"]["resources"]
    expected = original["resources"].keys() - {"rattle-proofs-0.4.2.tar.xz"}
    require(archives.keys() == expected, "Unexpected archive manifest")
    folder = out / "files"
    host = "rattle-host-0.4.2.tar.xz"
    names = {p.name for p in folder.iterdir() if p.name != ".git"}
    require(names == expected | {"SHA256SUMS", host + ".sha256"}, "Unexpected archive list")
    combined, sums = hashlib.sha256(), []
    for name in sorted(expected):
        require(digest(folder / name) == archives[name], f"Different archive: {name}")
        if name.startswith(host + "."):
            combined.update((folder / name).read_bytes())
            sums.append(f"{archives[name]}  {name}\n")
    require((folder / "SHA256SUMS").read_text() == "".join(sums), "Host part manifest differs")
    require((folder / (host + ".sha256")).read_text() == f"{combined.hexdigest()}  {host}\n"
            and digest(out / host) == combined.hexdigest(), "Joined host archive differs")
    return dict(source=COMMIT, stage_seconds=times, compiler_generations=chain,
                installed_files=count, sorted_file_manifest_sha256=inventory,
                archives=archives, different_from_distribution=changes)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("out", type=Path)
    parser.add_argument("--json", action="store_true", help="Print the comparison as JSON")
    args = parser.parse_args()
    result = compare(args.out)
    if args.json:
        print(json.dumps(result, indent=2))
    else:
        print("Both compiler generations and receipts match the release.")
        print("The 39-file comparison with the published kit still differs at bin/rattle-host.")
        print("Separate proof records and independent machines are outside this check.")
        print(f"Frozen recipe matched: {result['installed_files']} installed files "
              f"and {len(result['archives'])} archives.")


if __name__ == "__main__":
    try:
        main()
    except (OSError, KeyError, ValueError) as error:
        raise SystemExit(f"compare_fixed: {error}")
