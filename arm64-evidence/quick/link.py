#!/usr/bin/env python3
# SPDX-License-Identifier: Apache-2.0
"""Check the real AArch64 link crate with the Mac compiler and existing compiler contracts."""
import argparse
from hashlib import sha256
import json
from pathlib import Path
import re
import shutil
import subprocess
import sys

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent))
from build_reader import Reader

ROOT = HERE.parents[1]
BACKEND = ROOT / "rattle/compiler/backend"
A64 = BACKEND / "aarch64"
LIBS = "core os access global alloc heap std".split()
PREPARED = LIBS + "std_lemmas goal_lemmas limits machine_constants pool base encoding object a64_assembler".split()
NEW = ("a64_model", "a64_linux_chip", "a64_linux_user", "link")
TARGET = "//compiler/backend/aarch64/proofs/link:link"


def digest(path):
    checksum = sha256()
    with path.open("rb") as stream:
        for chunk in iter(lambda: stream.read(1024 * 1024), b""):
            checksum.update(chunk)
    return checksum.hexdigest()


def dependencies():
    reader = Reader({"a64_logic": "on", "a64_assembler": "on"})
    _, crates, names = reader.graph(TARGET)
    graph = {label.split(":")[-1]: [names[dep].split(":")[-1] for dep in crate.deps]
             for label, crate in crates.items()}
    if set(graph) != set(PREPARED).union(NEW) or len(graph) != len(crates):
        raise ValueError("the AArch64 link dependencies changed")
    return graph


def model(work):
    # The lock hashes omit the release headers. See logic/linux/table/model.bzl.
    tree = work / "rattle"
    lock = BACKEND / "refinement/model/source/model.lock"
    for line in lock.read_text().splitlines():
        expected, rel = line.split("  ")
        path = Path(rel)
        if path.is_absolute() or ".." in path.parts or path.suffix != ".antt":
            raise ValueError(f"unexpected model path {path}")
        data = (ROOT / "x86-model" / path).read_bytes()
        if data.startswith(b"-- Copyright "):
            lines = data.splitlines(keepends=True)
            for i, row in enumerate(lines):
                if row.startswith((b"-- SPDX-License-Identifier: ", b"-- Modified by ")):
                    data = b"".join(lines[i+1:])
                    break
        if sha256(data).hexdigest() != expected:
            raise ValueError(f"model hash mismatch for {path}")
        out = tree / "build/x86-model" / path.parts[0] / Path(*path.parts[3:])
        out.parent.mkdir(parents=True, exist_ok=True)
        out.write_bytes(data)
    # generate.py looks below its own Rattle tree. Keep that tree inside this run.
    source = A64 / "model/a64-linux"
    copy = tree / source.relative_to(ROOT / "rattle")
    shutil.copytree(source, copy)
    subprocess.run([sys.executable, "-IB", copy / "generate.py", work / "generated"],
                   stdin=subprocess.DEVNULL, check=True)


def overlay(work, crate, layers, names, without=()):
    # backend/aarch64/specs.bzl takes the last file at each path. The model
    # libraries become specs of real crates with the AArch64 proof names.
    files = {}
    for layer in layers:
        for path in layer.rglob("*.antt"):
            folder, *parts = path.relative_to(layer).parts
            if folder not in ("specs", "lemmas", "proofs", "src") or parts[0].removesuffix(".antt") in without:
                continue
            files[Path("specs" if folder == "src" else folder, *parts)] = path
    for name, path in files.items():
        text = path.read_text()
        for lib, target in names.items():
            for prefix in ("", r"package\."):
                if not prefix and re.search(r"^[ \t]*use [^ ]+ as " + lib + "[ \t]*$", text, re.M):
                    continue
                text = re.sub(r"(?<![A-Za-z0-9_.])" + prefix + lib + r"\.", f"Rattle.{target}.specs.", text)
        for omit in without:
            text = re.sub("^(pub )?mod " + omit + " *\n", "", text, flags=re.M)
        dest = work / "mounted" / crate / name
        dest.parent.mkdir(parents=True, exist_ok=True)
        dest.write_text(text)


def prepare(work, kit, prepared):
    pins = json.loads((ROOT / "community/mac-reproduction/0.4.2-delivery.json").read_bytes())
    if digest(kit / "bin/rattle-host") != pins["installed"]["bin/rattle-host"]:
        raise ValueError("expected the 0.4.2 host")
    work.mkdir(mode=0o700)
    job = work / "job"
    job.mkdir()
    (job / "kit").symlink_to(kit / "share/rattle", target_is_directory=True)
    for name in PREPARED:
        for suffix in ("interface", "rtc", "contracts", "contracts.below", "contracts.records", "contracts.layouts"):
            shutil.copyfile(prepared / f"{name}.{suffix}", job / f"{name}.{suffix}")
    shutil.copyfile(prepared / "hashes", job / "hashes")
    shutil.copytree(prepared / "extra", job / "extra")
    for folder in prepared.glob("Rattle*"):
        if folder.is_dir():
            shutil.copytree(folder, job / folder.name)
    model(work)
    rename = {"A64": "a64_model", "X86": "a64_linux_chip", "X86User": "a64_linux_user"}
    overlay(work, "a64_model", [A64 / "model/a64"], {"A64": "a64_model"}, ("Harness", "Tests"))
    overlay(work, "a64_linux_chip", [work / "generated/chip"], {"A64": "a64_model", "X86": "a64_linux_chip"})
    overlay(work, "a64_linux_user", [work / "generated/user"], rename)
    overlay(work, "link", [BACKEND / "link", A64 / "link"], rename)


def files(work, name, proof=False):
    base = work / "mounted" / name
    groups = [("proofs", "")] if proof else [("specs", ""), ("lemmas", "Lemmas/")]
    return [word for folder, prefix in groups for path in sorted((base / folder).rglob("*.antt"))
            for word in ("--antt", f"{prefix}{path.relative_to(base / folder)}={path}")]


def commands(work, compiler):
    job = work / "job"
    graph = dependencies()
    logic = ["--logic-hashes", "hashes"]
    for row in (job / "hashes").read_text().splitlines():
        name = row.split()[0]
        path = Path(name) if (job / name).is_dir() else Path("kit/logic") / name
        logic.extend(["--logic", f"{name}={path}"])
    logic += ["--checked-logic", "extra"]
    below = PREPARED.copy()
    for name in NEW:
        def command(step, *words):
            output = f"{name}.{step}"
            return [compiler, step, "--crate-name", name, "--threads", "2", "--output", output,
                    "--library-crates", ",".join(LIBS), *words]

        src = A64 / ("" if name == "link" else "proofs") / name / "src/lib.rt"
        inputs = [w for dep in graph[name] for w in ("--interface", dep + ".interface",
                                                     "--codegen-interface", dep + ".rtc")]
        deps = [w for dep in below for w in ("--contracts", dep + ".contracts")]
        yield command("interface", src, *inputs, "--codegen-output", name + ".rtc")
        yield command("contracts", src, *inputs, *logic, *deps, *files(work, name))
        if name == "link":
            deps += ["--contracts", "link.contracts"]
            yield command("theorem", src, *inputs, *logic, *deps, *files(work, name, proof=True))
            yield command("typing", "link.theorem", *logic, *deps)
        below.append(name)


def checked(work, compiler):
    job = work / "job"
    cache = job / "link.theorem.cache"
    host = digest(compiler)

    def metadata(name):
        data = (cache / f"Rattle-link-crate-{name}.oantt").read_bytes()
        if b"\n--@ holes []\n" not in data or b".bid-" + host.encode() + b"\n" not in data:
            raise ValueError(f"{name} has holes or the wrong checker stamp")
        return data

    needs = metadata("needs")
    names = ("link-returns-clause-body", "link-returns-then-is_small-clause-body",
             "link-returns-clause-succeeds", "write-returns-clause-body", "elf-write-returns-clause-body")
    for name in names:
        owner = "Elf" if name.startswith("elf-") else "Root"
        answers = metadata("proofs.Answers." + owner)
        if (f"--@ passes pub item {name}-goal ".encode() not in needs
                or f'"spelling":"{name}"'.encode() not in answers):
            raise ValueError(f"missing generated obligation or answer for {name}")
    outputs = [f"{name}.{ext}" for name in NEW for ext in ("interface", "rtc", "contracts")]
    outputs.extend(["link.theorem", "link.typing"])
    return {"host": host, "logic_hashes": digest(job / "hashes"), "answers": names,
            "outputs": {name: digest(job / name) for name in outputs}}


def expose_goals(work, command):
    # Omit only the answers for the two successful branches. Keep the actual
    # source, type definitions, contracts and default tactic in the trial.
    root = work / "mounted/link/proofs/Answers/Root.antt"
    text = root.read_text()
    for answer in ("link-returns-clause-body", "link-returns-then-is_small-clause-body"):
        start = text.index("pub " + answer + " :")
        end = text.index("\n\n", text.index("\n" + answer + " known =", start))
        text = text[:start] + text[end+2:]
    copy = work / "without-body.antt"
    copy.write_text(text)
    trial = command.copy()
    trial[trial.index("Answers/Root.antt=" + str(root))] = "Answers/Root.antt=" + str(copy)
    trial[trial.index("--output") + 1] = "missing.theorem"
    trial.extend(["--trial", "--only", "link", "--no-callees"])
    result = subprocess.run(trial, cwd=work / "job", stdin=subprocess.DEVNULL,
                            capture_output=True, text=True)
    (work / "missing.log").write_text(result.stdout + result.stderr)
    return body_goals(work, result.stderr, result.returncode)


def body_goals(work, diagnostic, exit_code):
    goals = [line.strip() for line in diagnostic.splitlines() if "goal " in line and "IsLinkedBody" in line]
    wanted = {"goal returns-then-is_small-clause-body": "write.result", "goal returns-clause-body": "write-2.result"}
    if (exit_code != 1 or (work / "job/missing.theorem").exists() or len(goals) != 2
            or {line.split(",")[0] for line in goals} != wanted.keys()
            or any("IfOk result (IsLinkedBody (as_linked objects.now))" not in line
                   or not line.endswith("result = " + wanted[line.split(",")[0]]) for line in goals)):
        raise ValueError(f"expected both link body goals, see {work / 'missing.log'}")
    for goal in goals:
        print(goal)
    return goals


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--kit", required=True, type=Path)
    parser.add_argument("--prepared", required=True, type=Path, help="trusted exports.py work directory")
    parser.add_argument("--work", required=True, type=Path, help="new private directory")
    parser.add_argument("--control", action="store_true", help="omit both link body answers in a separate trial")
    args = parser.parse_args()
    work, kit = args.work.resolve(), args.kit.resolve(strict=True)
    prepare(work, kit, args.prepared.resolve(strict=True))
    for command in commands(work, kit / "bin/rattle-host"):
        output = command[command.index("--output") + 1]
        print("Checking", output, flush=True)
        subprocess.run(command, cwd=work / "job", check=True, stdin=subprocess.DEVNULL)
        print(output, digest(work / "job" / output), flush=True)
        if output == "link.theorem":
            theorem = command
    result = checked(work, kit / "bin/rattle-host")
    if args.control:
        result["without_answers"] = expose_goals(work, theorem)
    (work / "link.json").write_text(json.dumps(result, indent=2, ensure_ascii=False) + "\n")


if __name__ == "__main__":
    main()
