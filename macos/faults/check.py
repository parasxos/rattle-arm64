#!/usr/bin/env python3
# SPDX-License-Identifier: Apache-2.0
"""Find the stage at which each toy fault is caught, in Rattle and in Rust, on Apple Silicon."""
import argparse
import hashlib
import json
import os
from pathlib import Path
import platform
import re
import subprocess
import sys
from unittest import mock

HERE = Path(__file__).resolve().parent
KINDS = {"arithmetic": ("add", "divide", "shift", "narrow", "constant"), "indexing": ("index", "range", "literal"),
         "missing value": ("unwrap", "arm"), "lifetime": ("scope", "moved", "changed", "dangling")}
CASES = [name for names in KINDS.values() for name in names]
# What the repaired versions return, with every tool.
RIGHT = dict.fromkeys(CASES, 255) | {"constant": 250, "literal": 3, "scope": 7, "moved": 7, "changed": 1, "dangling": 7}

# The same file is a module of plain Rattle as `case.rt`, and of the Rust dialect as `case.rs`.
DIALECTS = {"plain": "case.rt", "dialect": "case.rs"}
# A crate promises that it is safe, or also that it never panics.
PROMISES = {"safe": "", "never panics": "#![never_panics]\n"}
RATTLE_MAIN = "mod case;\n\nfn main() -> u8 {\n    case::run()\n}\n"
RUST_MAIN = "mod case;\n\nfn main() {\n    std::process::exit(case::run().into())\n}\n"
LEVELS = {"quick": (), "o3": ("-O3",), "baseline": ("--baseline",)}
RUST = {"rust debug": "0", "rust release": "3"}
COLUMNS = [*((d, p) for d in DIALECTS for p in PROMISES), *RUST]

# Where the faulty version of each case is caught, in the order of COLUMNS: C at compile time, P by the
# proof, R by a check at run time, and - for nowhere.
CAUGHT = {
}
GOAL = re.compile(r"\bgoal (\S+?)(?:, line \d+)? : ⟦(.*?)⟧")


def require(holds, message):
    if not holds:
        raise ValueError(message)


def digest(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def first_error(text):
    """The first error in a compiler's report, on one line."""
    lines = [line.strip() for line in text.splitlines() if re.match(r"\s*error\b", line)]
    return lines[0] if lines else ""


def goals(text):
    """The open goals that a refused proof names. Long ones wrap, behind comment signs."""
    return GOAL.findall(" ".join(re.sub(r"(?m)^\s*-- ?", "", text).split()))


class Checker:
    def __init__(self, prefix, work):
        self.prefix, self.work = prefix, work
        self.share = prefix / "share/rattle"
        # The installation is only read, so Python must not cache the driver in it.
        sys.dont_write_bytecode = True
        sys.path.insert(0, str(self.share / "host"))
        os.environ.update(RATTLE_MACOS_MIN="26.0", MACOSX_DEPLOYMENT_TARGET="26.0")
        import build
        import proof
        self.driver, self.proof, self.compiler = build, proof, prefix / "bin/rattle-host"
        self.core = self.share / "library/core/src/lib.rt"
        self.watcher = work / "watch"
        subprocess.run(["/usr/bin/clang", "-O2", "-Wall", "-Werror", HERE / "watch.c", "-o", self.watcher], check=True)

    def call(self, command, log, cwd=None, **options):
        result = subprocess.run(command, cwd=cwd, stdin=options.pop("stdin", subprocess.DEVNULL),
                                capture_output=True, text=True, **options)
        log.write_text(result.stderr, encoding="utf-8")
        require(result.returncode in (0, 1), f"{log.stem} ended with {result.returncode}\n{result.stderr[-2048:]}")
        return result

    def run(self, program):
        """How a program ends, with the first line that it prints on the way out."""
        result = subprocess.run([self.watcher, program], stdin=subprocess.DEVNULL, capture_output=True, text=True)
        require(result.returncode == 0 and re.fullmatch(r"(exit|signal) \d+\n", result.stdout), f"{program}: {result}")
        said = [line for line in result.stderr.splitlines() if line and not line.startswith("thread '")]
        return result.stdout.strip() + (f": {said[0]}" if said else "")

    def crate(self, name, version, dialect, promise):
        folder = self.work / name / version / f"{dialect}-{promise}".replace(" ", "-")
        folder.mkdir(parents=True)
        (folder / DIALECTS[dialect]).write_bytes((HERE / version / f"{name}.rs").read_bytes())
        (folder / "main.rt").write_text(PROMISES[promise] + RATTLE_MAIN, encoding="utf-8")
        answers = HERE / f"proofs/{name}.antt"
        (folder / "Lib.antt").write_bytes((answers if answers.exists() else HERE / "proofs/default.antt").read_bytes())
        return folder

    def link(self, image, program):
        self.driver.cross.check_image(image)
        subprocess.run(["/bin/sh", self.driver.cross.LINK, image, program], check=True, stdin=subprocess.DEVNULL,
                       capture_output=True)
        subprocess.run(["/usr/bin/codesign", "--verify", "--strict", program], check=True)

    def compiled(self, folder):
        """What each generator makes of a crate, with no proof."""
        found = {}
        for level, flags in LEVELS.items():
            image = folder / f"{level}.s"
            result = self.call([self.compiler, "build", "--unproved", "--threads", "2", "--target", "aarch64-macos",
                                *flags, "--library-crates", "core", "--crate-name", "app", "--output", image,
                                f"core={self.core}", f"app={folder / 'main.rt'},core"], folder / f"{level}.log")
            if result.returncode:
                require(first_error(result.stderr), f"no reason for a refusal in {folder}")
                found[level] = {"refused": first_error(result.stderr)}
            else:
                self.link(image, folder / level)
                found[level] = {"ran": self.run(folder / level)}
        return found

    def prove_library(self, folder):
        """The installed driver proves the library and one program. Keep its last two commands."""
        base = self.work / "library"
        base.mkdir()
        crates = [("core", self.core, ()), ("app", folder / "main.rt", ("core",))]
        projects = {"app": ({}, {"Lib.antt": folder / "Lib.antt"})}
        with mock.patch.object(self.proof.subprocess, "run", wraps=subprocess.run) as calls:
            self.proof.verify(self.compiler, self.share, crates, base, projects=projects)
        commands = [[str(word) for word in it.args[0]] for it in calls.call_args_list]
        require([it[1] for it in commands[-2:]] == ["theorem", "verdict"], "the driver has other steps")
        self.base, self.first, self.commands = base, str(folder), commands[-2:]

    def proved(self, folder):
        """The driver's own two commands for another program: its theorem, and the verdict that links it."""
        names = {"app.theorem": str(folder / "app.theorem"), "program.mir": str(folder / "program.mir")}
        for command in self.commands:
            step = command[1]
            words = [names.get(word, word.replace(self.first, str(folder))) for word in command]
            result = self.call(words, folder / f"{step}.log", cwd=self.base)
            if result.returncode:
                require(not (folder / "program.mir").exists(), f"a refused program was written in {folder}")
                return {"refused at": step, "goals": goals(result.stderr), "reason": first_error(result.stderr)}
        with (folder / "program.mir").open("rb") as mir, (folder / "image.s").open("xb") as image:
            subprocess.run([self.driver.EMITTER], stdin=mir, stdout=image, check=True)
        self.link(folder / "image.s", folder / "proved")
        return {"ran": self.run(folder / "proved")}

    def rust(self, name, version):
        folder = self.work / name / version / "rust"
        folder.mkdir()
        (folder / "case.rs").write_bytes((HERE / version / f"{name}.rs").read_bytes())
        (folder / "main.rs").write_text(RUST_MAIN, encoding="utf-8")
        found = {}
        for build, level in RUST.items():
            program = folder / f"o{level}"
            result = self.call(["rustc", "--edition", "2024", "-C", f"opt-level={level}", folder / "main.rs",
                                "-o", program], folder / f"o{level}.log", cwd=folder)
            found[build] = ({"refused": first_error(result.stderr)} if result.returncode
                            else {"ran": self.run(program)})
        return found


def caught(entry, column):
    """The stage at which a column of the table first stops this version of a case."""
    def ran(how):
        return "-" if how.startswith("exit ") and not how.startswith("exit 101:") else "R"
    if column in RUST:
        found = entry[column]
        return "C" if "refused" in found else ran(found["ran"])
    dialect, promise = column
    found = entry[dialect]
    refusals = {"refused" in it for it in found["unproved"].values()}
    require(len(refusals) == 1, "the generators don't agree on what compiles")
    if refusals == {True}:
        return "C"
    proof = found["proofs"][promise]
    return "P" if "refused at" in proof else ran(proof["ran"])


def check(checker, names, record):
    crates = {}
    for name in names:
        for version in ("repaired", "faulty"):
            entry = record.setdefault(name, {})[version] = checker_entry = {}
            for dialect in DIALECTS:
                folders = {promise: checker.crate(name, version, dialect, promise) for promise in PROMISES}
                checker_entry[dialect] = {"unproved": checker.compiled(folders["safe"]), "proofs": {}}
                crates[name, version, dialect] = folders
            entry.update(checker.rust(name, version))
            print(f"compiled {version} {name}", flush=True)
    checker.prove_library(crates[names[0], "repaired", "plain"]["safe"])
    print("proved the library", flush=True)
    for (name, version, dialect), folders in crates.items():
        found = record[name][version][dialect]
        if "refused" in found["unproved"]["quick"]:
            continue
        for promise, folder in folders.items():
            found["proofs"][promise] = checker.proved(folder)
        print(f"proof of {version} {name}, {dialect}: {found['proofs']}", flush=True)


def judge(record):
    """Everything that differs from what the tables above say."""
    wrong = []
    for name, entry in record.items():
        want = f"exit {RIGHT[name]}"
        repaired = entry["repaired"]
        runs = [("rust", column, repaired[column]) for column in RUST]
        for dialect in DIALECTS:
            runs.extend((dialect, *it) for it in repaired[dialect]["unproved"].items())
            runs.extend((dialect, *it) for it in repaired[dialect]["proofs"].items())
        wrong.extend(f"repaired {name}, {tool}, {how}: {found}" for tool, how, found in runs if found != {"ran": want})
        stages = "".join(caught(entry["faulty"], column) for column in COLUMNS)
        if stages != CAUGHT.get(name):
            wrong.append(f"faulty {name} is caught at {stages}, not {CAUGHT.get(name)}")
    return wrong


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("prefix", type=Path, help="the installation that holds bin/rattle-host")
    parser.add_argument("work", type=Path, help="a directory to create")
    parser.add_argument("--only", nargs="+", choices=CASES, default=CASES)
    args = parser.parse_args()
    require((platform.system(), platform.machine()) == ("Darwin", "arm64"), "needs Apple Silicon")
    args.work.mkdir(parents=True)
    checker = Checker(args.prefix.resolve(strict=True), args.work.resolve())
    record = {}
    try:
        check(checker, args.only, record)
    finally:
        tools = {"compiler": digest(checker.compiler), "emitter": digest(checker.driver.EMITTER),
                 "rustc": subprocess.check_output(["rustc", "--version"], text=True).strip(),
                 "macOS": platform.mac_ver()[0]}
        (args.work / "results.json").write_text(json.dumps({"tools": tools, "cases": record}, indent=1,
                                                           ensure_ascii=False) + "\n", encoding="utf-8")
    wrong = judge(record)
    print("\n".join(wrong) or f"PASS {len(record)} faults and their repairs")
    sys.exit(bool(wrong))


if __name__ == "__main__":
    main()
