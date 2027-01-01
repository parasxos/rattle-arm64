#!/usr/bin/env python3
# SPDX-License-Identifier: Apache-2.0
"""Check two Quick builds from serialized objects through their signed Mac exit requests."""
import argparse
import json
from pathlib import Path
import shutil
import struct
import subprocess
import sys
import tempfile

HERE = Path(__file__).resolve().parent
MAC = HERE.parents[1]
SAMPLE = MAC / "modes/quick"
BASE = HERE.parent / "constant"
sys.path[:0] = [str(HERE), str(HERE.parent), str(MAC)]
import derive
import objects
import entry
import mode
import runtime
import validate
from install import native, digest, rejected


def build_case(kit, work, case):
    sys.path.insert(0, str(kit / "share/rattle/host"))
    import build
    from proof import project_files

    simple = case == "constant"
    project = BASE if simple else SAMPLE
    crates = build.roots(project / "app.crates")
    inputs = build.inputs(project / "app.crates", crates)
    cache = work / "cache"
    cache.mkdir(mode=0o700)
    program, image = work / "app", work / "image.elf"
    record = build.link_verdict(work, program, crates, inputs, False, project_files(crates),
                                cache, "quick", True, reuse_only=True)
    build.require_unchanged(inputs, "during compilation")
    wanted = json.loads(((HERE if simple else SAMPLE) / "record.json").read_bytes())
    if (record != wanted or not mode.first_quick(record) or record["fallbacks"]
            or not record["file_check"] or record["thread_starts"] or record["settings"]
            or record["writer"] != "rattle-native" or record["compiler_revision"] != objects.REVISION):
        raise ValueError(f"{case}: require the recorded first Quick attempt and native file check")
    files = {"source/app": project / "main.rt", "compiler": build.COMPILER, "linker": build.NATIVE,
             "checker": build.CHECKER, "image": image, "output": program,
             "verdict.mir": work / "program.mir", "transformed.mir": work / "transformed.mir"}
    if {key: digest(path) for key, path in files.items()} != record["inputs"]:
        raise ValueError("the files differ from the Quick build record")
    if simple:
        baseline = json.loads((BASE / "record.json").read_bytes())
        for name in ("source/app", "verdict.mir"):
            if record["inputs"][name] != baseline["inputs"][name]:
                raise ValueError(f"{name} differs from the baseline")
    for name in ("Program.oantt", "Quoted-app.oantt", "Quoted-core.oantt"):
        if digest(work / "program.mir.cache" / name) != digest(work / "image.elf.cache" / name):
            raise ValueError(f"{name} changed between verdicts")
    rows = mode.function_report(image, program, record, True, files["verdict.mir"])
    expected = [("app::main", 8)] if simple else [("app::main", 48), ("app::identity", 12)]
    if [(r["name"], r["size"]) for r in rows if r["name"].startswith("app::")
            and r["generator"] == "quick"] != expected:
        raise ValueError("unexpected Quick application symbols")
    trace = work / "diagnostic"
    trace.mkdir()
    shutil.copyfile(files["verdict.mir"], trace / "replay.mir")
    (trace / "hints.txt").write_text("".join(str(work / (name + ".bodies")) + "\n"
                                             for name, _, _ in crates))
    return record


def stages(case, trace, result, record):
    """The packed workers and verdict must come from this one direct Quick link."""
    workers = [("12930405624297993497", "app::main")]
    if case == "identity":
        workers.append(("890338538787183432", "app::identity"))
    if result["log"] != [f"Made {item} {name}" for item, name in workers]:
        raise ValueError("unexpected worker, generator or order")
    if not mode.first_quick(record) or record["fallbacks"]:
        raise ValueError("no Quick witness after retry or fallback")

    def attempt(receipt):
        return [int(receipt["level"] == "quick"), receipt["attempt"],
                len(receipt["retries"]), len(receipt["fallbacks"])]

    # A failed Quick check leaves the requested level unchanged in the receipt.
    note = "the specialized program failed a check, so nothing is optimized"
    retry = dict(record, attempt=2, retries=[note], fallbacks=[note])
    if mode.first_quick(retry):
        raise ValueError("the fallback through another generator retained a Quick claim")
    fields = dict(attempt=attempt(record), retried=attempt(retry),
                  versions=(trace / "versions").read_bytes(),
                  worker=(trace / ("worker-" + workers[0][0])).read_bytes())
    if case == "identity":
        copy = (trace / ("worker-" + workers[1][0])).read_bytes()
        changed = bytearray(copy)
        changed[8] ^= 1  # origin id, before the packed body and code
        fields.update(instance_worker=copy, other_origin=changed)
    return fields


def observe(work, case, trace):
    image, program = work / "image.elf", work / "app"
    fields = runtime.extract(image, program, constant=True)
    for name in ("head", "stack", "mov", "tail"):
        del fields[name]
    data = program.read_bytes()
    words, calls, segments = runtime.holds.check(image.read_bytes(), data, native=True)
    names = ["app::main"] if case == "constant" else ["app::main", "app::identity"]
    offsets = validate.check(image, program, names)
    start = fields["base"] + fields["entry"]
    symbols = {name: fields["base"] + addr for name, addr, _ in validate.symbols(image)}
    if (symbols["_ignore_action"] != start + 0xc40 or fields["call"] != start + 0x5c8
            or symbols["app::main"] != fields["main"]):
        raise ValueError("unexpected Quick startup or main")

    def read(pc, size):
        pos = runtime.holds.offset_of(segments, pc, size)
        return struct.unpack_from(f"<{size // 4}I", data, pos)

    at = 32
    commands = []
    for _ in range(runtime.holds.number(data, 16, 4)):
        kind, length = struct.unpack_from("<II", data, at)
        if kind == 0x19 and data[at + 8:at + 24].rstrip(b"\0") == b"__RTEXT":
            commands.append(data[at:at + length])
        at += length
    command, = commands
    obj = (trace / "input-0.object").read_bytes()
    changed = bytearray(obj)
    changed[29 if case == "constant" else 146] ^= 0x20 if case == "constant" else 1
    fields.update(command=command, file_size=len(data), code=4 * words, calls=calls,
                  offset=offsets["app::main"], start_bl=fields.pop("bl"),
                  argv=read(start, 0xcc), sysinfo=read(start + 0xcc, 4)[0],
                  auxv=read(start + 0xd0, 0x40), setup=read(start + 0x450, 0x178),
                  stubs=read(fields["main"] + 4 * words, 160), captured=obj, changed=changed)
    before = (work / "program.mir").read_bytes()
    after = (work / "transformed.mir").read_bytes()
    fields.update(before=before[:-8], after=after[:-8])
    if case == "constant":
        mov, ret = read(fields["main"], 8)
        fields.update(mov=mov, ret=ret)
    else:
        body = read(fields["main"], 48)
        instance = symbols["app::identity"]
        extend, move, ret = read(instance, 12)
        fields.update(head=body[:4], argument=body[5], bl=body[6], tail=body[7:],
                      instance=instance, extend=extend, move=move, ret=ret,
                      verdict=before, transformed=after)
    return fields


def clauses(work):
    """Use the driver's actual predicates with their original data types."""
    passes = entry.COMPILER / "backend/passes"
    common = passes / "common/theory/src"
    quick = passes / "quick-specialize"

    def clause(path, head):
        text = path.read_text()
        if text.count(head) != 1:
            raise ValueError(f"{path}: expected one {head}")
        return text[text.index(head):].split("\n\n", 1)[0]

    output = work / "Clauses.antt"
    output.write_text("\n\n".join([
        """from Prim.Native.Nat use ℕ
from Rattle.macho_writer.specs.Foreign use IsTame
from Rattle.macho_writer.specs.Inlined use Functions
from RattleDenotation.Denotation use can_start
from RattleDenotation.Operations use Invocation, call
from RattleDenotation.Program use Program, no_foreign_code
from RattleInstances.Program use IsAmong
from RattleLanguage.Syntax use Function, FunctionId
from RattleLanguage.Types use Concrete, Declarations, Environment, instantiate
from RattleLanguage.Value use Callee, Value
from std.Bool use Bool, cond, true
from std.List use List, []
from std.Option use Option, some, none
from std.Path use ◌≡◌""",
        clause(common / "Copying.antt", "abbrev pub Instances :"),
        clause(common / "Copying.antt", "pub record Starts "),
        clause(common / "Proofs/Copying.antt", "abbrev pub CallsInstance :"),
        clause(quick / "theory/src/Specialized.antt", "pub record AreInstances "),
        clause(quick / "theory/src/Specialized.antt", "abbrev pub DeclaresAmong :"),
        clause(quick / "executable/specs/Specializes.antt", "abbrev pub only_kept :"),
    ]) + "\n")
    return [common / "Foreign.antt", common / "Inlined.antt", output]


def proof(kit, work, fields, case):
    simple = case == "constant"
    name = "Answer" if simple else "Identity"
    specs = [runtime.module(work, fields), HERE.parent / "Runtime.antt",
             MAC / "modes/optimised/Pack.antt", HERE.parent / "branch/Startup.antt", HERE / "Shared.antt"]
    if not simple:
        specs.extend([*clauses(work), *derive.predicates(work), SAMPLE / "Specialized.antt",
                      HERE / "Instance.antt", HERE / "Derive.antt"])
    specs.append(HERE / (name + ".antt"))
    out = entry.elaborate(kit, work, runtime.processor(work), specs)
    roots = []
    folder = out / "quotes.contracts.cache"
    folder.mkdir()
    for module in ("Quoted-app", "Quoted-core"):
        shutil.copyfile(work / "program.mir.cache" / (module + ".oantt"), folder / (module + ".oantt"))
        roots.append(module + ".code")
    root = entry.PREFIX + name + "."
    entry.modules(out, work / "modules", [*roots, root + "joined"])
    args = "".join(f' "{x}"' for x in roots)
    trial = work / "trial.core.antt"
    names = ["captured", "attempt", "versions", "worker"]
    controls = {"changed": "captured", "retried": "attempt"}
    if not simple:
        names.append("instance_worker")
        controls["other_origin"] = "instance_worker"
    for field in [None, *controls]:
        observed = "".join(f' "{entry.PREFIX}Observed.{field if controls.get(field) == x else x}"'
                           for x in names)
        goal = f'"Quick.file" : "{root}Joined"{args}{observed} (\\nat 42)'
        trial.write_text(f'{goal}\n"Quick.file" = "{root}joined"\n')
        p = subprocess.run([kit / "bin/antt-core", "--kernel", "new", "--allow-native-ext",
                            "nat,char,string", "-j", "3", "--show", "Quick.file", "modules", trial.name],
                           cwd=work, text=True, capture_output=True, timeout=120)
        if field:
            label = {"changed": "changed application object", "retried": "retry through baseline",
                     "other_origin": "changed worker origin"}[field]
            print(case, label, "refused", rejected(p.returncode, p.stdout + p.stderr, "Quick.file"))
        else:
            lines = p.stdout.splitlines()
            if (p.returncode or len(lines) < 3 or lines[-1] != "passed" or lines[-3] != goal
                    or not lines[-2].endswith("; axioms: none")):
                raise ValueError(f"Quick proof failed\n{p.stdout[-800:]}\n{p.stderr[-800:]}")
            print(case, "Quick.file passed without axioms")


def verify(kit, generation, case, work):
    native(kit / "bin/antt-core")
    record = build_case(kit, work, case)
    trace = work / "diagnostic"
    result = objects.capture(kit, generation, trace, record)
    pinned = json.loads((HERE / "objects.json").read_text())[case]
    if result["objects"] != pinned:
        raise ValueError(f"{case}: different input objects or order")
    print(case, len(pinned), "object inputs decoded and relinked to the checked image")
    fields = observe(work, case, trace)
    fields.update(stages(case, trace, result, record))
    proof(kit, work, fields, case)
    if digest(work / "app") != record["inputs"]["output"]:
        raise ValueError("the signed file changed")
    result = subprocess.run([work / "app"], stdin=subprocess.DEVNULL, capture_output=True, timeout=10)
    if result.returncode != 42 or result.stdout or result.stderr:
        raise ValueError(f"unexpected run: {result}")
    print(case, "exited with 42 and no output")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--kit", required=True, type=Path)
    parser.add_argument("--generation", required=True, type=Path, help="0.4.2 gen2 beside sources/")
    parser.add_argument("--case", choices=("constant", "identity"))
    args = parser.parse_args()
    kit = args.kit.resolve(strict=True)
    generation = args.generation.resolve(strict=True)
    for case in ([args.case] if args.case else ["constant", "identity"]):
        with tempfile.TemporaryDirectory() as work:
            verify(kit, generation, case, Path(work).resolve())


if __name__ == "__main__":
    try:
        main()
    except (OSError, ValueError, KeyError, subprocess.SubprocessError) as error:
        raise SystemExit(f"quick: {error}")
