#!/usr/bin/env python3
# SPDX-License-Identifier: Apache-2.0
"""Check one O3 specialization against the verdict's quoted MIR on Apple Silicon."""
import argparse
import json
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parents[1] / "proofs"))
import entry
from install import digest, native, rejected

FILES = "Optimised.files"
ROOT = "Optimised.agrees"
REJECTS = "Optimised.rejects"
SPEC = "Rattle-relation-specs"


def compile_case(kit, work, source, expected):
    """Retain the two verdicts' private outputs. Refuse an uncached core build."""
    import build
    import proof
    from proof_cache import NotProved

    work.mkdir()
    manifest = work / "app.crates"
    manifest.write_text("app main.rt core\n")
    (work / "main.rt").write_bytes(source)
    binary = work / "app"
    crates = build.roots(manifest)
    cache = work / "cache"
    cache.mkdir(mode=0o700)
    try:
        receipt = build.link_verdict(work, binary, crates, build.inputs(manifest, crates), False,
                                     proof.project_files(crates), cache, "o3", True, reuse_only=True)
    except NotProved as error:
        raise ValueError("the kit needs the matching logic and core proof records") from error
    if (receipt["settings"] != ["-O3", "--whole-program"] or receipt["attempt"] != 1
            or receipt["fallbacks"] or receipt["retries"] or receipt["thread_starts"]):
        raise ValueError("need a first successful O3 build with no fallback or thread starts")
    files = {"source/app": work / "main.rt", "verdict.mir": work / "program.mir",
             "transformed.mir": work / "transformed.mir", "image": work / "image.elf",
             "compiler": kit / "bin/rattle-host", "linker": kit / "bin/rattle-native",
             "checker": kit / "share/rattle/host/rattle-mac-check", "output": binary}
    if {key: digest(path) for key, path in files.items()} != receipt["inputs"]:
        raise ValueError("O3 files differ from their record")
    quoted = {}
    for name in ("Program", "Quoted-app", "Quoted-core"):
        filename = name + ".oantt"
        quoted[name] = digest(work / "program.mir.cache" / filename)
        if quoted[name] != digest(work / "image.elf.cache" / filename):
            raise ValueError(f"{name} differs between the two verdicts")
    run = subprocess.run([binary], stdin=subprocess.DEVNULL, capture_output=True, timeout=10)
    if run.returncode != expected or run.stdout or run.stderr:
        raise ValueError(f"unexpected run: {run}")
    return {"build": receipt, "verdict_modules": quoted, "observed_exit": run.returncode}


def elaborate(kit, work):
    """Elaborate the independent proof against the exact logic of the source verdict."""
    logic = Path("kit/logic")
    pins = logic / "hashes"
    options = ["--logic-hashes", pins]
    for line in (work / pins).read_text().splitlines():
        name = line.split()[0]
        options.extend(["--logic", f"{name}={logic / name}"])
    (work / "lib.rt").touch()
    subprocess.run([kit / "bin/rattle-host", "contracts", "--crate-name", "relation",
                    "--threads", "3", "--output", "relation.contracts", "lib.rt",
                    "--checked-logic", "checked", *options,
                    "--antt", f"Lib.antt={HERE / 'Relation.antt'}",
                    "--antt", f"Pack.antt={HERE / 'Pack.antt'}"], cwd=work, check=True)
    # entry.modules collects the closure from checked/ and *.contracts.cache/.
    quotes = work / "quotes.contracts.cache"
    quotes.mkdir()
    for name in ("Quoted-app.oantt", "Quoted-core.oantt"):
        shutil.copyfile(work / "program.mir.cache" / name, quotes / name)
    entry.modules(work, work / "modules", ["Quoted-app.code", "Quoted-core.code", SPEC + ".agrees"])


def numbers(data):
    """Literal bytes only. Reconstruction from MIR constructors lives in AnTT."""
    arg = '{0} "Prim.Native.Nat.ℕ"'
    end = f'"RattleGenerated.Terms.nil" {arg}'
    return "".join(f'"RattleGenerated.Terms.cons" {arg} (\\nat {n}) (' for n in data) + end + ")" * len(data)


def trial(before, after, n):
    args = f'"Quoted-app.code" "Quoted-core.code" ({numbers(before)}) ({numbers(after)}) (\\nat {n})'
    files = (f'"{FILES}" : "{SPEC}.Files" {args}\n'
             f'"{FILES}" = "{SPEC}.files" (\\nat {n})\n')
    agrees = (f'"{ROOT}" : "{SPEC}.Agrees" {args} "{FILES}"\n'
              f'"{ROOT}" = "{SPEC}.agrees"\n')
    rejects = (f'"{REJECTS}" : "{SPEC}.Disagrees" {args} "{FILES}"\n'
               f'"{REJECTS}" = "{SPEC}.rejects"\n')
    return files, agrees, rejects


def kernel(checker, work, source, name, *, negative=False):
    path = work / "trial.core.antt"
    path.write_text(source)
    run = subprocess.run([checker, "--kernel", "new", "--allow-native-ext", "nat,char,string",
                          "-j", "3", "--show", name, "modules", path.name],
                         cwd=work, capture_output=True, text=True, timeout=90)
    if negative:
        return rejected(run.returncode, run.stdout + run.stderr, name)
    lines = run.stdout.splitlines()
    if (run.returncode or len(lines) < 7 or lines[-1] != "passed"
            or not lines[-3].startswith(f'"{name}" : ') or not lines[-2].endswith("; axioms: none")):
        raise ValueError(f"proof of {name} failed\n{run.stdout[-600:]}\n{run.stderr[-600:]}")
    return {"root": name, "checked": lines[2], "dependencies": lines[-2]}


def check(kit, work):
    checker = kit / "bin/antt-core"
    native(checker)
    sys.path.insert(0, str(kit / "share/rattle/host"))
    good, other = work / "good", work / "other"
    source = (HERE / "main.rt").read_bytes()
    good_run = compile_case(kit, good, source, 42)
    other_run = compile_case(kit, other, source.replace(b"42", b"43"), 43)
    elaborate(kit, good)
    # Keep the original verdict even when substituting the other successful
    # transformation. File checksums are outside the kernel, covered by SHA256.
    before = (good / "program.mir").read_bytes()[:-8]
    after = (good / "transformed.mir").read_bytes()[:-8]
    changed = (other / "transformed.mir").read_bytes()[:-8]
    files, agrees, _ = trial(before, after, 42)
    success = kernel(checker, good, files + agrees, ROOT)
    wrong_files, wrong_claim, rejects = trial(before, changed, 43)
    # Ensure it is a valid second encoding and independently check what it returns.
    encoded = kernel(checker, good, wrong_files, FILES)
    different = kernel(checker, good, wrong_files, SPEC + ".different_returns")
    disproof = kernel(checker, good, wrong_files + rejects, REJECTS)
    refused = kernel(checker, good, wrong_files + wrong_claim, ROOT, negative=True)
    # Keeping 42 as the proposed argument must fail at the byte relation itself.
    unfaithful, _, _ = trial(before, changed, 42)
    misread = kernel(checker, good, unfaithful, FILES, negative=True)
    return {"original": good_run, "control": other_run, "kernel": "new",
            "checker_sha256": digest(checker), "relation": success,
            "control_encoding": encoded, "control_result": different, "disproof": disproof,
            "refused": {ROOT: refused, FILES: misread}}


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--kit", required=True, type=Path)
    args = parser.parse_args()
    try:
        with tempfile.TemporaryDirectory() as folder:
            print(json.dumps(check(args.kit.resolve(strict=True), Path(folder).resolve()), indent=2))
    except (ValueError, OSError, subprocess.SubprocessError) as error:
        parser.exit(1, f"optimised: {error}\n")
