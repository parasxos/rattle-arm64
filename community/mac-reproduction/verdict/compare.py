#!/usr/bin/env python3
# SPDX-License-Identifier: Apache-2.0
"""Compare a recorded Mac generation with the ARM64 Linux CLI proof view, offline."""
import argparse
from hashlib import sha256
import json
from pathlib import Path
import subprocess
import sys
import tempfile

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[2]
sys.path[:0] = [str(HERE.parent), str(ROOT / "arm64-evidence"), str(ROOT / "macos/optimizer")]
from check import COMMIT, TAG, git, require
import build_reader as br
import capture

CHECKED = "579d2d49d28f9c0946e343bcca74045b042b314f"
BACKEND = "78d511692e98cb11fa89a620b7aca5ad63889bd5"
RECEIPT = "f176cd174134e778c371f6a6e0aab58f5310cf7f3d97a1f1cfabfac52890054a"
DEFINES = dict(a64_logic="on", a64_assembler="on", a64_quick="on")
TARGET = "//compiler/cli/rattle:rattle"
GENERATED = {"table_listings", "logic_hashes", "compiler_source"}
# Include ordered edges, rule options, file lists and .rt bytes, even of identical crates.
REVIEWED = {
    CHECKED: "5708f8db7eaf58ea2ea1b8937ee44f0081e795ed5e83f5a5b9921f6f5ca88b0e",
    COMMIT: "39bba23ab0a7b3ca2e3837bc83e3e9a46d8f07137c9fb9d5af52d6fa3a844184",
}


def digest(path):
    return sha256(path.read_bytes()).hexdigest()


def backend_records():
    """Check that these four source directories are unchanged since the archived backend tests."""
    record = (ROOT / "arm64-evidence/proof-run/run.tsv").read_text().splitlines()
    for name in ("admission", "adapters", "mac_adapters", "hosted"):
        folder = "compiler/backend/aarch64/" + name
        row = f"test\t//{folder}:{name}_test\tPASSED\t"
        require(sum(line.startswith(row) for line in record) == 1, "Missing test record: " + name)
        tree = ":rattle/" + folder
        require(git("rev-parse", BACKEND + tree) == git("rev-parse", COMMIT + tree),
                "Backend source changed since its test: " + name)


def receipt(path):
    record = json.loads((HERE.parent / "0.4.2-delivery.json").read_bytes())
    second = record["generations"][1]
    raw = path.read_bytes()
    require(record["source"] == COMMIT and sha256(raw).hexdigest() == second["receipt"] == RECEIPT,
            "Expected the recorded 0.4.2 gen2 receipt")
    data = json.loads(raw)
    require(data["seed_sha256"] == second["seed"] and data["outputs"]["rattle"] == second["output"]
            and data["status"] == "complete" and data["proved"] is False and not data["reused"],
            "Unexpected generation result")
    return data


def mac(tree, data):
    units, sources = data["units"], data["sources"]
    require(capture.plan(tree) == units, "Mac labels, source roots or dependencies changed")
    require(capture.compiler_id(units, sources) == data["compiler_id"], "Wrong source ID")
    require(data["writer_source"] == sources["compiler/cli/src/macos.rt"], "Different host translator")
    generated = {u["source"] for u in units if u["name"] in GENERATED}
    for path, want in sources.items():
        if path not in generated:
            require(digest(tree / path) == want, "Source mismatch: " + path)
    for path, want in data["host"].items():
        require(digest(tree.parent / path) == want, "Host mismatch: " + path)
    graph = {}
    for unit in units:
        folder = unit["source"].rsplit("/", 1)[0] + "/"
        files = {p[len(folder):]: h for p, h in sources.items() if p.startswith(folder) and p.endswith(".rt")}
        require(unit["source"] in sources, "Absent source root: " + unit["source"])
        graph[unit["name"]] = (br.label("//" + unit["label"], ""), unit["deps"], files)
    require(len(graph) == len(units) == data["crates"], "Duplicate or missing Mac crate")
    return graph


def linux(tree):
    br.ROOT = tree
    root, crates, names = br.Reader(DEFINES).graph(TARGET)
    require(root == TARGET, "Unexpected CLI root")
    graph, rules = {}, {}
    for label, crate in crates.items():
        name = label.split(":")[-1]
        paths = [p for p in crate.srcs if p.endswith(".rt")]
        files = {p.split("/src/", 1)[1]: digest(tree / p) for p in paths}
        require(len(files) == len(paths) and (not files) == (name in GENERATED),
                "Missing, duplicate or unaccounted source in " + name)
        deps = [names[d].split(":")[-1] for d in crate.deps]
        graph[name] = (label, deps, files)
        # External AnTT file paths include the temporary directory.
        rules[name] = vars(crate).copy()
        for key in ("specs", "proofs"):
            rules[name][key] = [p.removeprefix(str(tree.parent) + "/") for p in rules[name][key]]
    require(len(graph) == len(crates), "Duplicate Linux crate name")
    return graph, rules


def fingerprint(view):
    return sha256(json.dumps([DEFINES, view], sort_keys=True).encode()).hexdigest()


def delta(mac_graph, linux_graph):
    rows = ["crate\tmac_label\tlinux_label\tmac_deps_only\tlinux_deps_only\tdifferent_rt"]
    for name in sorted(mac_graph.keys() | linux_graph.keys()):
        left, a, x = mac_graph.get(name, ("-", [], {}))
        right, b, y = linux_graph.get(name, ("-", [], {}))
        files = sorted(k for k in x.keys() | y.keys() if x.get(k) != y.get(k))
        if name in GENERATED:
            files = ["generated"]
        if left != right or a != b or files:
            rows.append("\t".join((name, left, right, ",".join(sorted(set(a) - set(b))) or "-",
                                   ",".join(sorted(set(b) - set(a))) or "-", ",".join(files) or "=")))
    return "\n".join(rows) + "\n"


def read(revision, data=None):
    with tempfile.TemporaryDirectory() as tmp:
        paths = ["rattle/compiler", "rattle/library", "rattle/bazel", "rattle/third_party",
                 "x86-model/x86/antt", "x86-model/x86-user/antt", "x86-model/third_party/lean4"]
        if data:
            paths.extend(p for p in data["host"] if p.startswith("macos/"))
        with subprocess.Popen(["git", "archive", revision, *paths], cwd=ROOT, stdout=subprocess.PIPE) as archive:
            subprocess.run(["tar", "-xf", "-", "-C", tmp], stdin=archive.stdout, check=True)
            require(archive.wait() == 0, "Cannot read " + revision)
        tree = Path(tmp) / "rattle"
        view = linux(tree)
        require(fingerprint(view) == REVIEWED[revision], "Unreviewed Linux graph at " + revision)
        return view, mac(tree, data) if data else None


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("generation", type=Path)
    data = receipt(parser.parse_args().generation)
    require(git("rev-parse", TAG + "^{commit}").decode().strip() == COMMIT, "Different release tag")
    backend_records()
    (checked, before), _ = read(CHECKED)
    (release, after), generation = read(COMMIT, data)
    changes = {k for k in checked.keys() | release.keys()
               if checked.get(k) != release.get(k) or before.get(k) != after.get(k)}
    require(changes == {"macho_writer"}, "Unexpected changes since the Linux verdict")
    require(delta(generation, release) == (HERE / "changes.tsv").read_text(),
            "Unreviewed differences between Mac and Linux")
    common = generation.keys() & release.keys()
    equal = sum(generation[k][2] == release[k][2] for k in common)
    print(f"Linux CLI at the recorded check and at 0.4.2: {len(checked)} and {len(release)} crates."
          " Only macho_writer changed in this comparison.")
    print(f"Mac gen2: {len(generation)} crates. Shared: {len(common)}. Matching .rt sets: {equal}."
          f" Changed: {len(common) - equal - len(GENERATED)}. Generated: {len(GENERATED)}.")
    print("Source and graph comparison only. The Mac generation is unproved.")


if __name__ == "__main__":
    main()
