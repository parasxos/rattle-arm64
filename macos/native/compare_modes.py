#!/usr/bin/env python3
# SPDX-License-Identifier: Apache-2.0
"""Compare archived 0.4.2 builds of a constant, an O3 retry and a foreign call."""
import argparse
import hashlib
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile

HERE = Path(__file__).resolve().parent
MAC = HERE.parent
sys.path.insert(0, str(HERE))
import replay
from replay import digest, require

# The comparison is fixed to replay.MANIFEST even in a later kit.
VERSION = "0.4.2"

# These receipts have separate, example-specific proofs. Bind the claims to
# the whole receipts, including fallback history, not just the input hashes.
CONSTANT = {
    "baseline": ("constant", "e92b5c8e1c0349a98ebdb7441357d1cfe722fda92a4febb8b60730b9bcf11dfa", 220),
    "quick": ("quick", "6b130101729e10d4dcd31e4e75ba18be76b21df2ba04e0720085f26f9b9c35f0", 230),
    "o3": ("optimized", "6f1b1960d333862f9138e49bd0557a2f8f6a24a34b3636db917bc301021f98e7", 210),
}
RETRY = {
    "baseline": "1c65ee4f7f21796250b9e183bcdf8336526ec96a8e64ad9c5dd77d3edb3c82e9",
    "quick": "a10ae081b4862f8b7a6c35fb35a765a51807ed0ae103d168c4328e122c34b7a2",
    "o3": "607bac2629cbaa275227e38eddc7536a06eb94d289934c9c8484a8f85fba87fc",
}
TRIALS = {"baseline": "Constant.trial", "quick": "Quick.file", "o3": "Optimized.trial"}
FOREIGN = "68c6cb00ee704f6908deeb32e20f1e77958bf34921221a517adabd14c7bbaf2f"
SOURCES = {"constant": ("app", MAC / "proofs/constant/main.rt"),
           "retry": ("copies", MAC / "hosted/modes-example/copies.rt"),
           "foreign": ("foreign", HERE / "comparison/foreign.rt")}
FLAGS = {"baseline": [], "quick": ["--quick"], "o3": ["--o3"]}


def pinned(path, expected):
    raw = path.read_bytes()
    require(hashlib.sha256(raw).hexdigest() == expected, f"changed evidence: {path}")
    return json.loads(raw)


def checked(name, level, record, manifest):
    inputs = record["inputs"]
    require(record["level"] == level and record["compiler_revision"] == manifest["source"],
            f"{name}: wrong mode or revision")
    for tool, path in replay.TOOLS.items():
        require(inputs[tool] == manifest["installed"][path], f"{name}: wrong {tool}")
    crate, source = SOURCES[name]
    sources = {k: v for k, v in inputs.items() if k.startswith("source/")}
    require(sources == {"source/" + crate: digest(source)}, f"{name}: different source")
    require(record["thread_starts"] == [] and record["attempt"] == 1 + len(record["retries"]),
            f"{name}: unexpected threads or attempt history")
    if name == "constant":
        require(not record["retries"] and not record["fallbacks"], "constant proof requires first attempt")
    elif level == "o3":
        require(record["attempt"] == 3 and record["retries"] == record["fallbacks"]
                and all("stack frame is too large" in note for note in record["retries"]),
                "expected the two stack retries")
    elif level == "quick":
        require(not record["retries"] and len(record["fallbacks"]) == 2 and
                all("left to the baseline generator" in note for note in record["fallbacks"]),
                "expected the two Quick fallbacks")
    else:
        require(not record["retries"] and not record["fallbacks"], "unexpected baseline retry")
    replay.scope(record.copy())


def records():
    manifest = pinned(replay.MANIFEST, replay.PIN)
    constant = {level: pinned(MAC / "proofs" / folder / "record.json", sha)
                for level, (folder, sha, _) in CONSTANT.items()}
    retry = {level: pinned(HERE / "comparison" / (level + ".json"), sha)
             for level, sha in RETRY.items()}
    foreign = pinned(HERE / "comparison/foreign.json", FOREIGN)
    for name, rows in (("constant", constant), ("retry", retry)):
        require(rows.keys() == FLAGS.keys(), f"{name}: expected three modes")
        for level, record in rows.items():
            checked(name, level, record, manifest)
        require(len({r["inputs"]["verdict.mir"] for r in rows.values()}) == 1,
                f"{name}: different verdict MIR across modes")
    require(foreign["source"] == digest(SOURCES["foreign"][1]) and
            foreign["compiler"] == manifest["installed"]["bin/rattle-host"], "different foreign example")
    return {"constant": constant, "retry": retry, "foreign": {"shared": foreign}}


def fresh(name, level, expected):
    """Use the installed driver with packed records only. Never run the application."""
    kit = replay.KIT
    # The release driver emits the original receipt. The preview launcher
    # replaces Quick's coverage text. Never use that text for eligibility.
    build = kit / "share/rattle/host/build.py"
    manifest = pinned(replay.MANIFEST, replay.PIN)
    require(digest(build) == manifest["installed"]["share/rattle/host/build.py"], "different host driver")

    crate, source = SOURCES[name]
    with tempfile.TemporaryDirectory() as tmp:
        work = Path(tmp).resolve()
        project, record = work / "app.crates", work / "record.json"
        program, image, mir = work / "app", work / "image.elf", work / "program.mir"
        (work / source.name).write_bytes(source.read_bytes())
        project.write_text(f"{crate} {source.name} core\n")
        flags = [] if level == "shared" else FLAGS[level]
        if name == "constant" and level != "baseline":
            flags = [*flags, "--no-fallback"]
        print(f"Checking {name} ({level})", file=sys.stderr, flush=True)
        run = subprocess.run([kit / "tools/python3", "-IB", build, project, "--default", "--prove",
                              *flags, "-o", program, "--keep-image", image, "--keep-mir", mir, "--record", record],
                             env={**os.environ, "RATTLE_PROOF_CACHE": str(work / "cache"), "RATTLE_PROOF_JOBS": "1"},
                             capture_output=True, text=True, stdin=subprocess.DEVNULL)
        if name == "foreign":
            require(run.returncode == 1 and expected["error"] in run.stderr.splitlines() and
                    "Rattle verdict foreign" in run.stderr.splitlines() and
                    not any(p.exists() for p in (program, mir, image, record)), "expected foreign refusal: " + run.stderr)
            return {"result": "refused at shared MIR verdict"}
        require(run.returncode == 0 and "Proof cache reused 1 of 1 crates" in run.stderr, run.stderr)
        require(json.loads(record.read_bytes()) == expected, f"{name} {level}: fresh record differs")
        subprocess.run(["/usr/bin/codesign", "--verify", "--strict", program], check=True)
        return replay.replay(expected.copy(), program, image, mir)["replay"]


def describe(name, rows, rebuild):
    result = {"source_sha256": digest(SOURCES[name][1]), "modes": {}, "whole_program_proved": False}
    if name == "foreign":
        failure = rows["shared"]
        result.update(intersection=["shared MIR verdict refused"], error=failure["error"],
                      omissions=["No accepted MIR, native image, file check or exit proof."],
                      modes={level: "generator not reached" for level in CONSTANT})
        if rebuild:
            result["fresh"] = fresh(name, "shared", failure)
        return result

    if name == "constant":
        result.update(intersection=["same ARM64 Linux MIR verdict", "native file check",
                                    "archived modeled exit_group(42) for each exact file"],
                      modeled_launch_assumptions=[
                          "Recorded zero-slide layout, initial stack, thread frame and flat memory.",
                          "Recorded startup responses, instruction placement and trusted native reductions."],
                      omissions=["The kernel proofs are archived. This command never reruns them.",
                                 "No general compiler, Darwin launch, runtime or exit theorem."])
    else:
        result.update(intersection=["same ARM64 Linux MIR verdict", "native file check"],
                      omissions=["No example-specific translation or exit proofs.",
                                 "Failed specializations are absent from the successful attempt."])
    for level, row in rows.items():
        inputs = row["inputs"]
        view = replay.scope(row.copy())
        mode = {"attempt": row["attempt"], "retries": row["retries"], "fallbacks": row["fallbacks"],
                "settings": row["settings"], "verdict_mir": inputs["verdict.mir"],
                "transformed_mir": inputs.get("transformed.mir"), "image": inputs["image"],
                "output": inputs["output"], "general_gap": view["first_missing_link"],
                "assumptions": view["active_assumptions"]}
        if name == "constant":
            mode["archived_proof"] = {"root": TRIALS[level], "steps": CONSTANT[level][2], "exit_request": 42}
        if rebuild:
            mode["fresh"] = fresh(name, level, row)
        result["modes"][level] = mode
    return result


def require_source(expected):
    source = replay.KIT / "SOURCE"
    message = (f"--fresh requires the {VERSION} kit with SOURCE {expected}. "
               "Omit --fresh to view the archived comparisons.")
    try:
        actual = source.read_text().strip()
    except (OSError, UnicodeError) as error:
        raise ValueError(f"{message} Cannot read {source}.") from error
    require(actual == expected, message)


def main(args):
    parser = argparse.ArgumentParser(prog="rattle-mac replay --modes", description=__doc__, allow_abbrev=False)
    parser.add_argument("--case", choices=SOURCES, help="restrict the report to one example")
    parser.add_argument("--fresh", action="store_true", help=f"repeat verdicts and file checks with the {VERSION} kit")
    parser.add_argument("--require-whole-program", action="store_true", help="fail unless a process theorem is established")
    options = parser.parse_args(args)
    try:
        require(not options.require_whole_program, "no whole-program proof: --whole-program is an O3 build setting")
        data = records()
        baseline = data["constant"]["baseline"]
        source = baseline["compiler_revision"]
        if options.fresh:
            require_source(source)
            replay.release(baseline)
        report = {name: describe(name, rows, options.fresh)
                  for name, rows in data.items() if not options.case or name == options.case}
        evidence = {"version": VERSION, "source": source,
                    "driver_checks": "fresh" if options.fresh else "archived only",
                    "kernel_proofs_replayed": False, "application_executed": False}
        print(json.dumps({"evidence": evidence, "examples": report}, indent=2))
    except (OSError, ValueError, KeyError, TypeError, subprocess.SubprocessError) as error:
        parser.exit(1, f"replay --modes: {error}\n")


if __name__ == "__main__":
    main(sys.argv[1:])
