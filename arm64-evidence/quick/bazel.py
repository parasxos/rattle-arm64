#!/usr/bin/env python3
# SPDX-License-Identifier: Apache-2.0
"""Read six Quick proof gates from an existing Bazel workspace. No build or kernel replay."""
import argparse
from hashlib import sha256
import json
import os
from pathlib import Path
import re
import sys
import xml.etree.ElementTree as ET

BASE = "compiler/backend/"
A64 = "aarch64/proofs/"
# Key, Bazel proof package first, then the source packages it overlays.
PACKAGES = {
    "link": (A64 + "link", "aarch64/link", "link"),
    "codegen": (A64 + "codegen", "aarch64/codegen", "codegen"),
    "specialized": (A64 + "specialized", "passes/quick-specialize/executable"),
    "specializing": ("build/specializing",),
    "backend": (A64 + "build", "aarch64/build", "build"),
    "macquick": (A64 + "refinement/macquick",),
}
# Require the corresponding generated obligations even for default tactic answers.
LINK = ("link-returns-clause-body link-returns-then-is_small-clause-body "
        "link-returns-clause-succeeds link-returns-then-is_small-clause-succeeds "
        "write-returns-clause-body write-returns-clause-succeeds")
GOALS = {
    "link": LINK + " elf-write-returns-clause-body",
    "codegen": "linked-link_with-returns",
    "specializing": "build_with-returns-clause-quick build-returns-clause-quick",
    "backend": "quick-executable-returns-clause-quick quick-executable-returns-clause-fresh",
}
MODULES = {
    "link": {"specs.Memory": "IsLinkedBody", "crate-proofs.Answers.Root": LINK,
             "crate-proofs.Answers.Elf": "elf-write-returns-clause-body"},
    "codegen": {"specs.Internal.Pieces": "IsLinkOf", "crate-proofs.Answers.Linked": GOALS["codegen"]},
    "specialized": {"specs.Driver": "AreBuiltFast", "specs.Lemmas.Items.Theorem": "items_are_built_fast"},
    "specializing": {"specs.Internal.Parts": "BuildsFast HasFastForm",
                     "specs.Lemmas.Joining": "fast_of_code fast_of_verdict",
                     "crate-proofs.Answers.Root": "build_with-returns-clause-quick"},
    "backend": {},
    "macquick": {"specs.Quick": "HasQuickForm mac_follows_quick mac_fair_quick mac_witness_quick",
                 "specs.BuiltBeside": "mac_follows_built_beside",
                 "specs.BuiltQuick": "quick_of_form quick_of_build quick_of_success"},
}


# Guard against accidentally selecting a revision with weaker clauses of the same name.
CLAUSES = {
    "aarch64/link/src/lib.rt": (
        "ensures succeeds { IsOk result ↔ CanLink (as_linked objects.now) }",
        "ensures body { IfOk result (IsLinkedBody (as_linked objects.now)) }"),
    "aarch64/codegen/specs/Internal/Pieces.antt": (
        "pub can_link : CanLink (as_linked objects) pub body : IsLinkedBody (as_linked objects) it.bytes",),
    "aarch64/codegen/proofs/Answers/Linked.antt": (
        "can_link = linked.succeeds.0 (search rules)", "body = linked.body"),
    "build/specializing/specs/Internal/Parts.antt": (
        "pub built : AreBuiltFast foreign limits config old main link.objects", "pub same : code.bytes ≡ bytes"),
    "build/specializing/src/lib.rt": (
        "ensures quick { IfOk result λ it. BuildsFast more.now limits config (map code_of crates.now) main it.bytes }",
    ) * 2,
    "aarch64/build/src/quick.rt": (
        "ensures quick { IfOk result λ it. BuildsFast program.assembly.now program.limits program.runtime "
        "(map code_of crates.now) program.main it.bytes }",
        "ensures fresh { IfOk result λ it. it.retries ≡ [] }"),
    A64 + "refinement/macquick/specs/Quick.antt": (
        "pub built : AreBuiltFast foreign limits config old main objects",
        "pub can_link : CanLink (as_linked objects)", "pub linked : IsLinkedBody (as_linked objects) bytes"),
    A64 + "refinement/macquick/specs/BuiltQuick.antt": (
        "linked = rw (← form.same) form.link.body", "→ result ≡ Ok it", "→ (it.retries ≡ []) × HasQuickForm",
        "(rw ok at fresh, quick_of_build (rw ok at quick) foreign holds tame)"),
}


def sources(root):
    # Include the overlay layers and follow the twin's linked source directories.
    result, unseen = {}, set(CLAUSES)
    for name, packages in PACKAGES.items():
        paths = [root / BASE / "aarch64/specs.bzl"]
        for package in packages:
            folder = root / BASE / package
            paths.append(folder / "BUILD.bazel")
            for sub in ("src", "specs", "proofs", "lemmas"):
                for top, _, leaves in os.walk(folder / sub, followlinks=True):
                    paths.extend(Path(top) / f for f in leaves if f.endswith((".rt", ".antt")))
        files, invalid = {}, []
        for path in paths:
            rel = str(path.relative_to(root / BASE))
            data = path.read_bytes()
            files[rel] = sha256(data).hexdigest()
            if rel in CLAUSES:
                unseen.discard(rel)
                text = " ".join(re.sub(r"(?m)^\s*(?://|--).*", "", data.decode()).split())
                for clause in set(CLAUSES[rel]):
                    if text.count(clause) != CLAUSES[rel].count(clause):
                        invalid.append(f"{rel}: expected {clause}")
        digest = sha256(json.dumps(files, sort_keys=True).encode()).hexdigest()
        result[name] = digest, sorted(invalid), max(p.stat().st_mtime_ns for p in paths)
    if unseen:
        raise ValueError(f"missing sources {sorted(unseen)}")
    return result


def xml_result(folder, package, name):
    xml = folder / "test.xml"
    if not xml.is_file():
        return "missing"
    try:
        tree = ET.parse(xml)
    except ET.ParseError:
        return "invalid"
    suites, cases = tree.findall("testsuite"), tree.findall(".//testcase")
    if tree.findall(".//failure") or tree.findall(".//error") or any(
            s.get(key, "0") != "0" for s in [tree.getroot(), *suites] for key in ("errors", "failures")):
        return "failed"
    test = f"{package}/{name}_test.sh"
    marker = f"Executing tests from //{package}:{name}_test"
    if (tree.getroot().tag != "testsuites" or len(suites) != 1 or len(cases) != 1 or suites[0].get("tests") != "1"
            or suites[0].get("name") != test or cases[0].get("name") != test
            or cases[0].get("status") != "run" or tree.findall(".//skipped")
            or suites[0].get("skipped", "0") != "0"
            or marker not in suites[0].findtext("system-out", "").splitlines()
            or not (folder / "test.log").is_file()
            or marker not in (folder / "test.log").read_text(errors="replace").splitlines()):
        return "invalid"
    return "passed"


def module(data, key, required, goals):
    body = re.search(rb"^--@ body (\d+)\n", data, re.M)
    if not body or int(body[1]) != len(data) - body.end():
        raise ValueError("truncated")
    head = data[:body.start()]
    # Recompute the AnTT envelope seal as in antt-formats/src/envelope.rs.
    lines = head.splitlines(keepends=True)
    checksum = sha256()
    for part in lines + [memoryview(data)[body.end():]]:
        if isinstance(part, bytes) and part.startswith((b"--@ seal ", b"--@ head ", b"--@ digest ")):
            continue
        checksum.update(len(part).to_bytes(8, "little"))
        checksum.update(part)
    if len(lines) < 2 or lines[1] != f"--@ seal {checksum.hexdigest()}\n".encode():
        raise ValueError("bad seal")
    kernel = re.search(rb"^--@ kernel (antt-checked-\S+)$", head, re.M)
    if not kernel or f"--@ module {key}\n".encode() not in lines:
        raise ValueError("wrong module or kernel")
    for field in ("holes", "axioms", "rests-on"):
        if f"--@ {field} []\n".encode() not in lines:
            raise ValueError(f"unresolved {field}")
    if goals:
        found = {goal.decode() for goal in re.findall(rb"^--@ passes pub item (\S+)-goal ", head, re.M)}
    else:
        interface = re.search(rb"^--@ interface (.+)$", head, re.M)
        if not interface:
            raise ValueError("no interface")
        found = {e["spelling"] for e in json.loads(interface[1])["exports"] if e["pub"]}
    missing = set(required.split()) - found
    if missing:
        raise ValueError("missing " + ", ".join(sorted(missing)))
    return kernel[1].decode()


def required(name):
    items = dict(MODULES[name])
    if name in GOALS:
        items["crate-needs"] = GOALS[name]
    return items


def collect(root):
    before = sources(root)
    rows = {}
    for name, packages in PACKAGES.items():
        package = BASE + packages[0]
        dest = root / "bazel-bin" / package
        logs = root / "bazel-testlogs" / package / (name + "_test")
        digest, clauses, changed = before[name]
        missing, invalid, kernels, checked = [], clauses.copy(), set(), {}
        for step in ("contracts", "theorem", "typing"):
            file = dest / f"{name}.{step}"
            if not file.is_file() or file.stat().st_size == 0:
                missing.append(step)
            elif file.stat().st_mtime_ns < changed:
                invalid.append(f"{step} predates source")
        for suffix, items in required(name).items():
            step = "contracts" if suffix.startswith("specs.") else "theorem"
            key = f"Rattle-{name}-{suffix}"
            path = dest / f"{name}.{step}.cache" / (key + ".oantt")
            if not path.is_file():
                missing.append(suffix)
                continue
            if path.stat().st_mtime_ns < changed:
                invalid.append(f"{suffix} predates source")
            try:
                kernels.add(module(path.read_bytes(), key, items, suffix == "crate-needs"))
                checked[suffix] = items.split()
            except (ValueError, KeyError) as error:
                invalid.append(f"{suffix}: {error}")
        xml = xml_result(logs, package, name)
        if xml == "passed" and (logs / "test.xml").stat().st_mtime_ns < changed:
            invalid.append("test predates source")
        rows[name] = {"xml": xml, "missing": missing, "invalid": invalid,
                      "kernels": sorted(kernels), "source": digest, "checked": checked}
    if before != sources(root):
        raise ValueError("source changed while reading outputs")
    return rows


def observations(folder):
    """Use only the captured fields. A previous judge may have compared another checkout."""
    records = {}
    for path in sorted(folder.glob("*.json")):
        data = path.read_bytes()
        parsed = json.loads(data)
        rows = parsed.get("gates", parsed)
        if rows.keys() != PACKAGES.keys():
            raise ValueError(f"{path.name}: expected all six gates")
        records[sha256(data).hexdigest()] = rows
    if not records:
        raise ValueError("no Quick observations")
    return records


def recovered(current, name, target, records):
    # A prior row may replace lost cache checks only. Keep the live XML and stage files mandatory.
    row = dict(current)
    expected = {key: items.split() for key, items in required(name).items()}
    kernels = set(row["kernels"])
    lost = set(expected) - row["checked"].keys()
    previous = None
    conflicts = set()
    for digest, gates in records.items():
        old = gates[name]
        if old["xml"] == "failed" or old.get("log") == "failed" or old.get("state") == "failed":
            row["observed_failure"] = digest
        if old["source"] != row["source"] or old.get("target", target) != target:
            conflicts.add("different source or target")
        if old["invalid"] or old["xml"] not in ("passed", "missing") or "restored_from" in old:
            conflicts.add("invalid or derived observation")
        if any(expected.get(k) != v for k, v in old["checked"].items()):
            conflicts.add("different module checks")
        kernels.update(old["kernels"])
        if (previous is None and old["xml"] == "passed" and not old["missing"]
                and len(old["kernels"]) == 1 and old["checked"] == expected):
            previous = digest, old
    if len(kernels) > 1:
        conflicts.add("different kernels")
    if conflicts:
        row["invalid"] = row["invalid"] + sorted(conflicts)
    if (previous and lost and lost == set(row["missing"]) and row["xml"] == "passed"
            and not row["invalid"] and not row.get("observed_failure")
            and all(expected.get(k) == v for k, v in row["checked"].items())):
        digest, old = previous
        row.update(checked=old["checked"], kernels=old["kernels"], missing=[],
                   evicted=sorted(lost), restored_from=digest)
    return row


def judge(rows, reference, log, observed=None):
    states = {}
    for name, packages in PACKAGES.items():
        package = BASE + packages[0]
        label = f"//{package}:{name}"
        row = recovered(rows[name], name, label + "_test", observed or {})
        test = re.escape(label) + "_test"
        failure = re.search(rf"^(?:ERROR:.*(?:{re.escape(label)}(?:_test)?\b|/{re.escape(package)}/BUILD\.bazel:)"
                            rf"|FAIL:\s+{test}\b|{test}[ \t]+.*(?:FAIL|TIMEOUT|FLAKY))", log, re.M)
        passed = re.search(rf"^{test}[ \t]+(?:\(cached\)[ \t]+)?PASSED\b", log, re.M)
        digest, clauses, _ = reference[name]
        matched = digest == row["source"]
        complete = row["checked"] == {k: v.split() for k, v in required(name).items()}
        if failure or row["xml"] == "failed" or row.get("observed_failure"):
            state = "failed"
        elif not matched or clauses or row["invalid"] or row["xml"] == "invalid" or len(row["kernels"]) > 1:
            state = "mismatch"
        elif not complete or not passed or row["xml"] != "passed" or row["missing"] or len(row["kernels"]) != 1:
            state = "pending"
        else:
            state = "passed"
        states[name] = dict(row, target=label + "_test", state=state, matched=matched,
                            log="failed" if failure else "passed" if passed else "pending")
    status = {gate["state"] for gate in states.values()}
    kernels = {k for gate in states.values() for k in gate["kernels"]}
    if "failed" in status:
        verdict = "failed"
    elif status == {"passed"} and len(kernels) == 1:
        verdict = "passed"
    else:
        verdict = "incomplete"
    return {"quick_gates": verdict, "kernels": sorted(kernels), "gates": states}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    source = parser.add_mutually_exclusive_group(required=True)
    source.add_argument("--collect", type=Path, help="Rattle root with bazel-bin and bazel-testlogs")
    source.add_argument("--snapshot", type=Path, help="JSON written by --collect")
    parser.add_argument("--reference", type=Path, help="trusted source checkout's rattle directory")
    parser.add_argument("--log", type=Path, help="Bazel log from the same run")
    parser.add_argument("--observed", type=Path, help="directory of trusted earlier JSON captures of this run")
    args = parser.parse_args()
    if args.collect:
        if args.observed:
            parser.error("--observed requires --snapshot")
        print(json.dumps(collect(args.collect), indent=2))
        return 0
    if not args.reference or not args.log:
        parser.error("--snapshot requires --reference and --log")
    result = judge(json.loads(args.snapshot.read_bytes()), sources(args.reference),
                   args.log.read_text(errors="replace"), observations(args.observed) if args.observed else None)
    print(json.dumps(result, indent=2))
    return {"passed": 0, "failed": 1, "incomplete": 2}[result["quick_gates"]]


if __name__ == "__main__":
    sys.exit(main())
