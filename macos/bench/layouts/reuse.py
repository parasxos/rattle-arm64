#!/usr/bin/env python3
# SPDX-License-Identifier: Apache-2.0
"""Compare how two Rattle compilers reuse the layouts of generic types.

  python3 -B macos/bench/layouts/reuse.py build KIT/bin/rattle-host WORK
  python3 -B macos/bench/layouts/reuse.py check WORK -o checked.json
  python3 -B macos/bench/layouts/reuse.py stack WORK -o stack.json
  python3 -B macos/bench/layouts/reuse.py time WORK -o times.json
  python3 -B macos/bench/layouts/reuse.py table results-m2.json

README.md says what is compared and what the numbers mean. `stack` needs the
Python package `unicorn`, and runs no program natively.
"""
import argparse
import hashlib
import json
import os
from pathlib import Path
import platform
import re
import shutil
import statistics
import struct
import subprocess
import sys
import urllib.request

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[2]
RATTLE = ROOT / "rattle"
sys.path[:0] = [str(ROOT / "macos"), str(ROOT / "macos/optimizer"), str(ROOT / "arm64-evidence/sensitivity")]
import capture  # noqa: E402
import cross  # noqa: E402

PEER = "https://raw.githubusercontent.com/wcygan/rattle/{}/rattle/compiler/backend/codegen/arm64_baseline/src/layout.rt"
# The commit that added the caches, and the one before it.
PEERS = {
    "before": ("771cce9502424a0cf441f0ae7cfb123aa6bfb0b0",
               "52164ea33864134bef8c97c4e466dcc8eb85f7cf22dfb672702f98546cd0127a"),
    "after": ("0db2e7ea01a1f36211b0c00c87d336a185fc0dac",
              "0567999179a3923e0a2994aa6896dfbea58691d8d359e0661c074aa8aae4a984"),
}
PEER_ROOT = """#![targets("x86_64-linux", "aarch64-linux")]
#![total(derives)]

pub mod layout;
"""
SHARED = ("bodies", "left_alone", "mentions", "reader", "summary")
MODES = {"baseline": "--baseline", "O3": "-O3"}
# The counting programs answer the same questions, and only their counts are used.
PROGRAMS = {"baseline": (False, "baseline"), "O3": (False, "O3"), "counting": (True, "O3")}

OURS = ("none", "items", "table", "both")
ENGINES = (*OURS, "before", "after")
WORKLOADS = ("closed", "unused", "generic", "library")
# The edits are to types of these.
EDITED = WORKLOADS[:3]
COUNTS = ("reused", "shared", "worked", "stopped", "too_deep", "guessed")
DEPTHS = (1, 2, 4, 5, 6, 8, 16, 32, 41, 42, 43, 44, 64, 100, 126, 127, 128, 129, 200)


def need(holds, why):
    if not holds:
        raise SystemExit(f"error: {why}")


def digest(data):
    return hashlib.sha256(data).hexdigest()


# Building


def put(path, text):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text)


def fetch(work):
    for name, (commit, expected) in PEERS.items():
        path = work / f"peer/{name}.rt"
        if not path.is_file():
            with urllib.request.urlopen(PEER.format(commit), timeout=60) as answer:
                put(path, answer.read().decode())
        need(digest(path.read_bytes()) == expected, f"{path} is not the file of commit {commit}")


def add_lines(text, additions):
    """Put a line before each line that a pattern matches, which has to be `count` lines."""
    lines = text.splitlines(keepends=True)
    for pattern, added, count in additions:
        found = [i for i, line in enumerate(lines) if re.fullmatch(pattern, line.strip())]
        need(len(found) == count, f"{len(found)} lines match {pattern}, not {count}")
        for i in reversed(found):
            indent = lines[i][:len(lines[i]) - len(lines[i].lstrip())]
            lines.insert(i, f"{indent}{added}\n")
    return "".join(lines)


def count_ours(folder):
    """What `Table` and `Layouts` do with a type, at the only places where they do it."""
    table, layouts = folder / "table.rt", folder / "layouts.rt"
    table.write_text(add_lines(table.read_text(), (
        (r"let place = self\.kept\.borrow\(found\);", "counts::reused();", 1),
        (r"let most = items\.limits\(\)\.max_held_types\(\);", "counts::stopped();", 1),
        (r"let definition = found\.as_type\(\)\?;", "counts::worked();", 1),
        (r"let arguments = self\.nodes\.unknowns\(definition\.generics\.parameter_count\);", "counts::worked();", 1),
        (r"let definition = found\.as_type\(\)\?;",
         "if found.root.is_some() { counts::too_deep(); }", 1),
    )))
    layouts.write_text(layouts.read_text().replace(
        "    if is_marked(seen, value.index) {\n        return Ok(());",
        "    if is_marked(seen, value.index) {\n        counts::shared();\n        return Ok(());"))
    need(layouts.read_text().count("counts::shared();") == 1, "layouts.rt has changed")


# Where wcygan's code gives a size without knowing the type: at its depth limit, or for a term that it
# can't follow. The first two patterns hold either, and what the line is under says which.
GUESSES = (
    (r"return Layout::new\((8|16), 8\);", "counts::{what}();\n{line}"),
    (r"Layout::new\(8, 8\)", "counts::{what}();\n{line}"),
    (r"None => (Layout::new\((8, 8|1, 1)\)),", "None => {{ counts::{what}(); {value} }}"),
    (r"_ => (0|16),", "_ => {{ counts::{what}(); {value} }}"),
)
GUESSED = {False: {"too_deep": 5, "guessed": 18}, True: {"too_deep": 6, "guessed": 20}}


def count_peer(text, is_after):
    """`field_ty` and what follows is for the code generator, and the benchmark never calls it."""
    layout, rest = re.split(r"(?=^pub fn field_ty\()", text, maxsplit=1, flags=re.M)
    out, is_deep, found = [], False, {"too_deep": 0, "guessed": 0}
    for line in layout.splitlines():
        code = line.strip()
        indent = line[:len(line) - len(code)]
        if "depth >= MAX_LAYOUT_DEPTH" in code:
            is_deep = True
        for pattern, form in GUESSES:
            if match := re.fullmatch(pattern, code):
                what = "too_deep" if is_deep else "guessed"
                found[what] += 1
                value = match[1] if match.lastindex else ""
                line = indent + form.format(what=what, line=line, value=value)
        if code == "}":
            is_deep = False
        out.append(line)
    text = add_lines("\n".join(out) + "\n", ((r"let has_tag = .*", "counts::worked();", 1),))
    if is_after:
        text = text.replace("    if (cached >> 32) != 0 {\n", "    if (cached >> 32) != 0 {\n        counts::reused();\n")
        need(text.count("counts::reused();") == 1, "the peer's cache has changed")
    need(found == GUESSED[is_after], f"other guesses than expected: {found}")
    return text + rest


def stage(work, counting):
    """Lay out the crates that aren't used from the repository as they are."""
    folder = work / ("counting" if counting else "timed")
    if folder.exists():
        shutil.rmtree(folder)
    shutil.copytree(HERE / "library", folder / "library")
    for name in SHARED:
        shutil.copyfile(RATTLE / f"compiler/backend/bodies/src/{name}.rt", folder / f"library/{name}.rt")
    for name in PEERS:
        text = (work / f"peer/{name}.rt").read_text()
        put(folder / f"{name}/lib.rt", PEER_ROOT)
        put(folder / f"{name}/layout.rt", count_peer(text, name == "after") if counting else text)
    if counting:
        shutil.copytree(RATTLE / "compiler/backend/abi/layout/src", folder / "layout")
        count_ours(folder / "layout")
    return folder


def crates(folder, counting):
    """(name, root, dependencies) of each crate, in order."""
    found = {}
    for label in ("compiler/backend/abi/layout", "compiler/engine"):
        for unit in capture.plan(RATTLE, label):
            found.setdefault(unit["name"], (RATTLE / unit["source"], unit["deps"]))
    counted = ["counts"] if counting else []
    all_ = [("counts", HERE / "counts/lib.rt", ["core", "std"])] if counting else []
    for name, (root, deps) in found.items():
        if name == "layout" and counting:
            root, deps = folder / "layout/lib.rt", [*deps, "counts"]
        all_.append((name, root, deps))
    if not counting:
        all_.append(("counts", HERE / "counts/lib.rt", ["core", "std"]))
    shared = ["core", "std", "base", "limits", "encoding", "mir"]
    all_.append(("mir_library", folder / "library/lib.rt", shared))
    for name in PEERS:
        all_.append((f"peer_{name}", folder / f"{name}/lib.rt",
                     ["core", "std", "base", "mir", "mir_library", *counted]))
    all_.append(("reuse", HERE / "src/main.rt",
                 [*shared, "layout", "pool", "engine", "mir_library", "counts", *(f"peer_{name}" for name in PEERS)]))
    # `counts` needs the library's crates, and `layout` needs `counts`.
    library = [unit for unit in all_ if unit[0] in cross.LIBRARY]
    return library + [unit for unit in all_ if unit[0] not in cross.LIBRARY]


def run(*command, **options):
    done = subprocess.run([str(word) for word in command], capture_output=True, stdin=subprocess.DEVNULL, **options)
    need(done.returncode == 0, f"{command[0]} {command[1]} failed: {done.stderr.decode()[-6000:]}")
    return done


def build(arguments):
    work = arguments.work.absolute()
    work.mkdir(parents=True, exist_ok=True)
    fetch(work)
    for name, (counting, mode) in PROGRAMS.items():
        folder = stage(work, counting)
        program = work / f"reuse-{name}"
        program.unlink(missing_ok=True)
        is_mac = arguments.target == "aarch64-macos"
        image = program.with_suffix(".s") if is_mac else program
        run(arguments.compiler, "build", "--unproved", "--target", arguments.target,
            "--library-crates", ",".join(cross.LIBRARY), "--crate-name", "reuse", "--output", image, MODES[mode],
            *(f"{crate}=" + ",".join([str(root), *deps]) for crate, root, deps in crates(folder, counting)))
        if is_mac:
            run("/bin/sh", cross.LINK, image, program)
            image.unlink()
        program.chmod(0o755)
        print(f"built {program}", flush=True)
    library(arguments.compiler, work)
    (work / "build.json").write_text(json.dumps({
        "compiler": digest(arguments.compiler.read_bytes()),
        "programs": {name: digest((work / f"reuse-{name}").read_bytes()) for name in PROGRAMS},
        "library": digest((work / "library.bodies").read_bytes()),
    }, indent=2) + "\n")


def own_bodies(file):
    """The bodies in a file of the `bodies` step, without what comes before and after them.

    `exports::write` of `compiler/cli` has the order: header, versions, limits, bodies, directory, footer."""
    start = file.index(b"\n") + 1
    need(file[:start].endswith(b" bodies\n"), "not a file of bodies")
    start += 8 + int.from_bytes(file[start:start + 8], "little") + 12
    footer = file[-24:]
    return file[start:len(file) - 24 - int.from_bytes(footer[12:16], "little")]


def library(compiler, work):
    """Write the MIR of the seven library crates, which is the input of the `library` workload."""
    folder = work / "library"
    folder.mkdir(exist_ok=True)
    whole = b""
    for name, deps in cross.LIBRARY.items():
        given = []
        for dep in deps:
            given += ["--interface", folder / f"{dep}.interface",
                      "--codegen-interface", folder / f"{dep}.codegen-interface"]
        for kind in ("interface", "codegen-interface", "bodies"):
            run(compiler, kind, "--library-crates", ",".join(cross.LIBRARY), "--crate-name", name,
                "--output", folder / f"{name}.{kind}", *given, f"library/{name}/src/lib.rt", cwd=RATTLE)
        own = own_bodies((folder / f"{name}.bodies").read_bytes())
        whole += len(own).to_bytes(8, "little") + own
    (work / "library.bodies").write_bytes(whole)


# Running


def parse(line):
    """A line of `name=value` words. Counts are lists."""
    found = {}
    for word in line.split():
        name, value = word.split("=", 1)
        if "," in value:
            found[name] = dict(zip(COUNTS, map(int, value.split(",")), strict=True))
        else:
            found[name] = int(value) if value.isdigit() and name != "digest" else value
    return found


def command(work, program, engine, workload, rounds):
    return [str(work / f"reuse-{program}"), engine, workload, str(rounds)]


def given(work, workload):
    return (work / "library.bodies").read_bytes() if workload.endswith("library") else b""


def answer(work, program, engine, workload, rounds=1):
    done = subprocess.run(command(work, program, engine, workload, rounds), input=given(work, workload),
                          capture_output=True, timeout=3600)
    need(done.returncode == 0, f"{program} {engine} {workload}: status {done.returncode}, {done.stderr.decode()}")
    return [parse(line) for line in done.stdout.decode().splitlines()]


def expected_deep(depth, by_argument):
    """The digest of the right sizes. Each level adds 8 bytes to a `u64`."""
    levels = range(depth + 1) if by_argument else [depth]
    value = 0
    for level in levels:
        value = value * 1_000_003 % 2**64 ^ 8 * (level + 1) + 1
    return f"{value:016x}"


def check(arguments):
    work, record = arguments.work.absolute(), {"runs": {}, "deep": {}, "edits": {}}
    for workload in WORKLOADS:
        runs = {engine: answer(work, "counting", engine, workload)[0] for engine in ENGINES}
        for engine, it in runs.items():
            timed = answer(work, "O3", engine, workload)[0]
            same = ("types", "functions", "asked", "known", "failed", "digest")
            need(all(it[key] == timed[key] for key in same), f"{engine} {workload}: counting changes the answer")
            record["runs"][f"{workload} {engine}"] = {
                key: value for key, value in it.items() if not key.endswith("_ns")}
        need(len({runs[engine]["digest"] for engine in OURS}) == 1, f"{workload}: our engines disagree")
        print(f"{workload}: ours agree, before and after "
              f"{'agree' if runs['before']['digest'] == runs['after']['digest'] else 'DIFFER'}", flush=True)
    for shape in ("deep", "nested"):
        right = {engine: [] for engine in (*OURS, "before", "after")}
        for engine in right:
            for depth in DEPTHS:
                it = answer(work, "counting", engine, f"{shape}-{depth}")[0]
                if it["digest"] == expected_deep(depth, shape == "nested"):
                    outcome = "right"
                elif it["known"] < it["asked"] or it["failed"]:
                    outcome = "refused"
                else:
                    outcome = "wrong"
                right[engine].append(outcome)
        record["deep"][shape] = {"depths": DEPTHS, **right}
    for workload in EDITED:
        for engine in ("both", "after"):
            edits = answer(work, "counting", engine, f"edit:{workload}", 5)
            need(all(it["stale"] == 0 for it in edits), f"{engine} {workload}: a stale layout after an edit")
            record["edits"][f"{workload} {engine}"] = [
                {key: value for key, value in it.items() if not key.endswith("_ns")} for it in edits]
    # Not every workload names every type, but each edit has to matter to one.
    for place in range(3):
        need(any(edits[place]["differs"] == "true" for edits in record["edits"].values()), "an edit changes nothing")
    print("edits: no stale layout")
    return record


def cost(work, program, engine, workload, rounds):
    """Nanoseconds by the program's own clock, and the whole process's cycles and instructions on a Mac."""
    timer = ["/usr/bin/time", "-l"] if platform.system() == "Darwin" else []
    done = subprocess.run([*timer, *command(work, program, engine, workload, rounds)],
                          input=given(work, workload), capture_output=True, timeout=3600)
    need(done.returncode == 0, f"{engine} {workload}: {done.stderr.decode()}")
    said = done.stderr.decode()
    counters = {name: int(match[1]) for name in ("cycles elapsed", "instructions retired")
                if (match := re.search(rf"(\d+)\s+{name}", said))}
    return [parse(line) for line in done.stdout.decode().splitlines()], counters


def time(arguments):
    work, passes = arguments.work.absolute(), arguments.passes
    record = {"passes": passes, "runs": {}, "edits": {}, "machine": machine_name(), "load": [os.getloadavg()[0]]}
    pairs = [(program, engine, workload) for program in ("O3", "baseline")
             for workload in WORKLOADS for engine in ENGINES]
    rounds, samples = {}, {pair: [] for pair in pairs}
    for pair in pairs:
        it = cost(work, *pair, 1)[0][0]
        rounds[pair] = max(3, min(2000, round(arguments.least * 1e9 / (it["declaring_ns"] + it["asking_ns"]))))
    for turn in range(passes):
        for pair in pairs if turn % 2 == 0 else reversed(pairs):
            # The difference leaves out the start of the process and the making of the workload.
            (one, few), (many, more) = cost(work, *pair, 1), cost(work, *pair, rounds[pair])
            left = {name: (more[name] - few[name]) / (rounds[pair] - 1) for name in more}
            samples[pair].append({"declaring_ns": many[0]["declaring_ns"] / rounds[pair],
                                  "asking_ns": many[0]["asking_ns"] / rounds[pair], **left})
        print(f"pass {turn + 1} of {passes}", flush=True)
    for pair, found in samples.items():
        record["runs"][" ".join(pair)] = {"rounds": rounds[pair], **summary(found)}
    edits = {}
    for turn in range(passes):
        for workload in EDITED:
            for engine in ("both", "after"):
                for it in cost(work, "O3", engine, f"edit:{workload}", arguments.edits)[0]:
                    edits.setdefault(f"{workload} {engine} {it['edit']}", []).append(
                        {name: it[name] / it["edits"] for name in ("updating_ns", "asking_ns")})
    record["edits"] = {name: summary(found) for name, found in edits.items()}
    record["load"].append(os.getloadavg()[0])
    return record


def machine_name():
    if platform.system() != "Darwin":
        return f"{platform.system()} {platform.machine()}"
    chip = run("/usr/sbin/sysctl", "-n", "machdep.cpu.brand_string").stdout.decode().strip()
    return f"{chip}, macOS {platform.mac_ver()[0]}"


def summary(samples):
    """The median and the least of each number."""
    return {name: [round(statistics.median(it[name] for it in samples)), round(min(it[name] for it in samples))]
            for name in samples[0]}


# The stack

PAINT = b"\xa5"
PAINTED = 32 << 20


def stack(arguments):
    """How far below the caller's stack pointer each phase writes, in Unicorn.

    The program reads the clock before it declares the types, before it asks and after it. Each time,
    this paints what is below the stack pointer, and then looks for the lowest byte that changed."""
    import machine

    class Painted(machine.State):
        def __init__(self, uc, case):
            super().__init__(uc, case)
            self.depths, self.base = [], None
            Painted.last = self

        def answer(self, frame):
            # The gate keeps the program's stack pointer in the frame while C runs on a stack of its own.
            self.pointer, = struct.unpack("<Q", self.uc.mem_read(frame + 144, 8))
            super().answer(frame)

        def call(self, number, x):
            if number == 113:
                self.mark()
            return super().call(number, x)

        def mark(self):
            if self.base is not None:
                below = bytes(self.uc.mem_read(self.base - PAINTED, PAINTED))
                self.depths.append(len(below.lstrip(PAINT)))
            self.base = self.pointer
            self.uc.mem_write(self.base - PAINTED, PAINT * PAINTED)

    machine.State = Painted
    work, record = arguments.work.absolute(), {}
    for program in ("O3", "baseline"):
        data = (work / f"reuse-{program}").read_bytes()
        image = machine.Image(data)
        # The program starts with its ELF header, which names the first instruction.
        first = image.symbols["_rat_image"]
        at = image.offset(first)
        need(data[at:at + 4] == b"\x7fELF", f"no ELF header in reuse-{program}")
        runner = machine.Machine(image, first + struct.unpack_from("<Q", data, at + 24)[0])
        for workload in (*WORKLOADS, *(f"{shape}-{depth}" for shape in ("deep", "nested") for depth in DEPTHS)):
            for engine in ENGINES if workload in WORKLOADS else ("none", "both", "before", "after"):
                case = machine.Case((engine, workload, "1"), given(work, workload))
                end = runner.run(data, case).end
                need(end == "status 0", f"{program} {engine} {workload}: {end}")
                need(len(Painted.last.depths) == 2, "the phases have changed")
                record[f"{program} {workload} {engine}"] = Painted.last.depths
            print(program, workload, flush=True)
    return record


# The tables of README.md


def table(arguments):
    """Prints them from a record that holds what `check`, `stack` and `time` wrote, under these names."""
    record = json.loads(arguments.record.read_text())
    checked, stacks, times = (record[name] for name in ("check", "stack", "time"))

    def rows(first, *others):
        print("| " + " | ".join(first) + " |\n|" + " --- |" * len(first))
        for row in others:
            print("| " + " | ".join(str(it) for it in row) + " |")
        print()

    for program in ("O3", "baseline"):
        print(f"Milliseconds for one round, {program}\n")
        rows(("Workload", *ENGINES), *(
            (workload, *(f"{sum(it[name][0] for name in ('declaring_ns', 'asking_ns')) / 1e6:.3g}"
                         for engine in ENGINES for it in [times["runs"][f"{program} {engine} {workload}"]]))
            for workload in WORKLOADS))
        if "instructions retired" in times["runs"][f"{program} none closed"]:
            print(f"Millions of instructions for one round, {program}\n")
            rows(("Workload", *ENGINES), *(
                (workload, *(f"{times['runs'][f'{program} {engine} {workload}']['instructions retired'][0] / 1e6:.3g}"
                             for engine in ENGINES)) for workload in WORKLOADS))
        print(f"Bytes of stack while asking, {program}\n")
        rows(("Workload", *ENGINES), *(
            (workload, *(f"{stacks[f'{program} {workload} {engine}'][1]:,}" for engine in ENGINES))
            for workload in WORKLOADS))
    print("Counts while asking\n")
    rows(("Workload", "Engine", "Asked", "Known", *COUNTS), *(
        (workload, engine, it["asked"], it["known"], *(it["asking"][name] for name in COUNTS))
        for workload in WORKLOADS for engine in ENGINES for it in [checked["runs"][f"{workload} {engine}"]]))
    print("Edits: microseconds to update and then to ask again\n")
    rows(("Workload", "Engine", "Edit", "Updating", "Asking"), *(
        (*name.split(), *(f"{it[part][0] / 1e3:,.0f}" for part in ("updating_ns", "asking_ns")))
        for name, it in times["edits"].items()))


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    steps = parser.add_subparsers(dest="step", required=True)
    it = steps.add_parser("build")
    it.add_argument("compiler", type=Path)
    it.add_argument("work", type=Path)
    it.add_argument("--target", choices=("aarch64-macos", "aarch64-linux"), default="aarch64-macos")
    for name in ("check", "stack", "time"):
        it = steps.add_parser(name)
        it.add_argument("work", type=Path)
        it.add_argument("-o", "--output", type=Path, required=True)
        if name == "time":
            it.add_argument("--passes", type=int, default=7)
            it.add_argument("--least", type=float, default=0.2, help="seconds of a timed run")
            it.add_argument("--edits", type=int, default=20)
    steps.add_parser("table").add_argument("record", type=Path)
    arguments = parser.parse_args()
    if arguments.step in ("build", "table"):
        return {"build": build, "table": table}[arguments.step](arguments)
    record = {"check": check, "stack": stack, "time": time}[arguments.step](arguments)
    arguments.output.write_text(json.dumps(record, indent=1, sort_keys=True) + "\n")


if __name__ == "__main__":
    main()
