# SPDX-License-Identifier: Apache-2.0
"""Compiles crates with the installed compiler up to its MIR, lowers each crate's MIR to one LLVM
module in dependency order, and links them."""
import collections
import concurrent.futures
import hashlib
import re
import shlex
import shutil
import subprocess
import sys
import time
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
sys.path[:0] = [str(HERE), str(ROOT / "arm64-evidence/validate"), str(ROOT / "macos"),
                str(ROOT / "macos/optimizer")]
import capture  # noqa: E402
import cross  # noqa: E402
import emit  # noqa: E402
import layouts  # noqa: E402
import mirfile  # noqa: E402
import unproved  # noqa: E402

CLANG = "/usr/bin/clang"
MACOS = ROOT / "rattle/compiler/backend/aarch64/macos"
CALLS = ROOT / "rattle/compiler/backend/aarch64/runtime/src/calls.rt"


def run(command, cwd, timeout=3600):
    done = subprocess.run([str(w) for w in command], cwd=cwd, capture_output=True, text=True,
                          timeout=timeout)
    if done.returncode:
        sys.exit(f"FAIL: {Path(command[0]).name} ended with {done.returncode}\n"
                 f"{done.stderr[-4000:]}")
    return done.stdout


def dumper(kit, work):
    """Builds `full-mir` from dump/main.rt and the compiler's crates of this checkout."""
    compiler = ROOT / "rattle/compiler"
    crates = [("std_lemmas", "lemmas/std", "std"), ("goal_lemmas", "lemmas/goals", "std_lemmas std"),
              ("limits", "limits", "goal_lemmas std"), ("stack", "base/stack", "goal_lemmas limits std"),
              ("base", "base", "goal_lemmas std_lemmas limits std"),
              ("encoding", "encoding", "base goal_lemmas std_lemmas limits std"),
              ("mir", "mir", "base stack encoding goal_lemmas std_lemmas limits std"),
              ("layout", "backend/abi/layout", "base stack mir goal_lemmas std_lemmas limits std")]
    work.mkdir()
    lines = []
    for name, path, below in crates:
        shutil.copytree(compiler / path / "src", work / name / "src")
        lines.append(f"{name} {name}/src/lib.rt {below}")
    shutil.copytree(HERE / "dump", work / "dump")
    lines.append(f"full_mir dump/main.rt {' '.join(c[0] for c in crates)} std")
    (work / "full-mir.crates").write_text("\n".join(lines) + "\n")
    run([kit / "bin/rattle-mac", work / "full-mir.crates", "-o", work / "full-mir",
         *unproved.words(kit)], work)
    return work / "full-mir"


def mir(kit, units, work):
    """Each crate's MIR, as the compiler's `mir` step writes it."""
    work.mkdir()
    libraries = ",".join(cross.LIBRARY)
    for unit in units:
        name = unit["name"]
        below = [w for d in unit["deps"]
                 for w in ("--interface", f"{d}.interface", "--codegen-interface", f"{d}.rtc")]
        for step, output, more in (("interface", f"{name}.interface", ["--codegen-output", f"{name}.rtc"]),
                                   ("mir", f"{name}.mir", [])):
            run([kit / "bin/rattle-host", step, "--crate-name", name, "--output", output,
                 "--library-crates", libraries, unit["path"], *below, *more], work)
        print(f"mir {name}", flush=True)
    return [work / f"{u['name']}.mir" for u in units]


def generate(antt, work):
    """The two generated sources that the compiler's command has, as `rattle/build` would hold them:
    the table's listings, which AnTT prints, and the hash of the compiler's own sources."""
    tree = ROOT / "rattle"
    tables = "compiler/backend/aarch64/tables"
    text = run([antt, "nf", "--whole", "--no-cache", f"{tables}/assembly/src/Print.antt", "text"], tree)
    made = work / f"build/{tables}/listings/src/lib.rt"
    made.parent.mkdir(parents=True)
    made.write_text((tree / tables / "listings/line.rt").read_text() + text.replace('"', ""))
    units = capture.plan(tree, "compiler/cli/bootstrap")
    files = {str(p.relative_to(tree)): hashlib.sha256(p.read_bytes()).hexdigest()
             for p in (tree / "compiler").rglob("*.rt")}
    files.update({str(p.relative_to(work)): hashlib.sha256(p.read_bytes()).hexdigest()
                  for p in (work / "build").rglob("*.rt")})
    hashed = work / "build/compiler/cli/source-hash/src/lib.rt"
    hashed.parent.mkdir(parents=True)
    hashed.write_text('#![dialect(Rust)]\npub const HASH: &[u8] = b"'
                      + capture.compiler_id(units, files) + '";\n')


def units_of(target, extra=(), generated=None):
    """The crates below a compiler crate, in dependency order, and then `extra`."""
    tree = ROOT / "rattle"
    found = capture.plan(tree, target)
    for unit in found:
        unit["path"] = tree / unit["source"]
        if unit["source"].startswith("build/"):
            unit["path"] = generated / unit["source"]
    return found + list(extra)


def syscalls():
    """The compiler's table of calls: each name's arm64 number and form. Also sets the forms' names,
    and those that runtime.c makes."""
    text = CALLS.read_text()
    forms = {name: int(number) for name, number in re.findall(r"pub const (\w+): u8 = (\d+);", text)}
    emit.FORM_NAMES.update({number: name for name, number in forms.items()})
    made = re.findall(r"^#define FORM_(\w+) (\d+)$", (HERE / "runtime.c").read_text(), re.M)
    for name, number in made:
        if forms.get(name) != int(number):
            sys.exit(f"FAIL: runtime.c's form {name} isn't the table's")
        emit.FORMS[int(number)] = int(number)
    found = re.findall(r'\("(\w+)", (\d+), \d+, (\w+)\)', text)
    return {name: (int(number), forms[form]) for name, number, form in found}


def translate(printed, server, work, edit=None):
    """One `.ll` for each crate. `edit` may change the dump's text first, for a control."""
    program = mirfile.Program()
    if edit:
        text = edit(printed.read_text())
        printed = work / "edited.txt"
        printed.write_text(text)
    program.read(printed)
    world = layouts.World(program, server)
    builder = emit.Builder(program, world, syscalls())
    modules, counts = [], {}
    for crate in program.crates:
        module = emit.Module(builder, crate)
        text = module.emit()
        counts[crate] = (module.functions, sum(1 for c, _, _ in builder.missing if c == crate))
        path = work / f"{crate}.ll"
        path.write_text(text)
        modules.append(path)
        print(f"llvm {crate}: {module.functions} functions, {counts[crate][1]} refusals", flush=True)
    return builder, modules, counts


def objects(modules, level="-O1", jobs=2):
    def one(path):
        run([CLANG, level, "-Wno-override-module", "-c", path, "-o", path.with_suffix(".o")],
            path.parent)
        return path.with_suffix(".o")

    with concurrent.futures.ThreadPoolExecutor(jobs) as pool:
        return list(pool.map(one, modules))


def link(built, work, main):
    """Links the modules with the runtime. `main` is the symbol of the entry function."""
    entry = work / "entry.ll"
    entry.write_text(f"declare void {main}(ptr)\n\ndefine void @rattle_main(ptr %r) {{\n"
                     f"  call void {main}(ptr %r)\n  ret void\n}}\n")
    run([CLANG, "-O1", "-w", f'-DSHIM="{MACOS / "shim.c"}"', f"-I{MACOS}", HERE / "runtime.c",
         MACOS / "gate.s", entry, *built, "-o", work / "program"], work)
    return work / "program"


def main_of(builder, crate):
    found = [i for i in builder.program.functions.values()
             if i.crate == crate and i.name == f"{crate}::main"]
    if len(found) != 1:
        sys.exit(f"FAIL: there isn't one main in {crate}")
    return builder.name("fn", found[0].name, (found[0].number, ()))


def inventory(builder):
    """The operations that are missing: how many functions each one stops, and an example."""
    found = collections.defaultdict(list)
    for crate, where, reason in builder.missing:
        kind, _, detail = reason.partition(": ")
        detail = re.sub(r"\d{6,}", "N", detail)
        found[kind, detail if kind not in ("extern-function", "generic-arguments") else ""].append(
            (crate, where))
    return ["\t".join((kind, detail, str(len(where)), f"{where[0][0]}: {where[0][1]}"))
            for (kind, detail), where in sorted(found.items())]
