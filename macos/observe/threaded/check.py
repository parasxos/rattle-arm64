#!/usr/bin/env python3
# SPDX-License-Identifier: Apache-2.0
"""Check an exact threaded O3 Mach-O, one native schedule and its output."""
import argparse
import json
import os
from pathlib import Path
import shutil
import struct
import subprocess
import sys
import tempfile
from types import SimpleNamespace

HERE = Path(__file__).resolve().parent
MAC = HERE.parents[1]
sys.path[:0] = [str(HERE.parent), str(MAC / "proofs"), str(MAC)]
import common
import entry
import runtime
import validate
from install import digest, native, rejected
from writers import check as writers

ROOT = entry.PREFIX + "Threaded."
WORKER = "std::thread::scoped::run#525d3fe6b781e687"


def build(kit, work):
    sys.path.insert(0, str(kit / "share/rattle/host"))
    import build as host
    from proof import project_files

    manifest = HERE / "app.crates"
    crates = host.roots(manifest)
    inputs = host.inputs(manifest, crates)
    cache = work / "cache"
    cache.mkdir(mode=0o700)
    program, image = work / "app", work / "image.elf"
    record = host.link_verdict(work, program, crates, inputs, False, project_files(crates),
                               cache, "o3", True, reuse_only=True)
    host.require_unchanged(inputs, "during build")
    files = {"source/app": HERE / "main.rt", "compiler": host.COMPILER, "linker": host.NATIVE,
             "checker": host.CHECKER, "image": image, "output": program,
             "verdict.mir": work / "program.mir", "transformed.mir": work / "transformed.mir"}
    if (record != json.loads((HERE / "record.json").read_bytes()) or not record["file_check"]
            or record["settings"] != ["-O3", "--whole-program"] or record["fallbacks"]
            or record["retries"] or record["attempt"] != 1 or record["thread_starts"] != ["app::main"]
            or {k: digest(v) for k, v in files.items()} != record["inputs"]
            or digest(HERE / "main.rt") != digest(writers.HERE / "main.rt")):
        raise ValueError("expected the recorded strict O3 writers build with one thread start")
    common.run("/usr/bin/codesign", "--verify", "--strict", program)
    print(common.host(), "strict O3, app::main starts a thread, signed", digest(program))


def observed(work):
    image, program = work / "image.elf", work / "app"
    fields = runtime.extract(image, program, constant=True)
    for name in ("head", "stack", "mov", "tail"):
        del fields[name]
    data, elf = program.read_bytes(), image.read_bytes()
    segments, _ = runtime.holds.mach(data)
    symbols = {name: fields["base"] + addr for name, addr, n in validate.symbols(image)}
    validate.check(image, program, ["app::main", WORKER, "app::main.thunk"])
    main, worker, write = (symbols[x] for x in ("app::main", WORKER, "_write"))
    if (main, worker, write, symbols["_spawn"], fields["call"]) != (
            fields["main"], 0x1000329e0, 0x100038d40, 0x1000387c0, 0x1000385e0):
        raise ValueError("unexpected threaded code layout")
    loads, size, _, _ = runtime.holds.image_of(elf)
    sites = [main + n for n in range(0, size, 4)
             if runtime.holds.number(elf, loads[1]["offset"] + n, 4) == 0xd4000001]

    def read(pc, fmt):
        return struct.unpack_from(fmt, data, runtime.holds.offset_of(segments, pc, struct.calcsize(fmt)))

    def words(pc, n):
        return read(pc, f"<{n}I")

    fields.update(worker=worker, write=write, wrapper=words(write, 5),
                  child=words(worker + 0xc4, 7), resume=words(worker + 0xe0, 16),
                  publish=words(worker + 0x1f8, 8), wake=words(0x100038c20, 8),
                  parent=words(main + 0x220, 6), replied=words(main + 0x238, 3),
                  acquire=words(main + 0x28c, 5), joined=words(main + 0x2c0, 5),
                  finish=words(main + 0x30c, 8), thunk=words(symbols["app::main.thunk"] + 0x94, 3),
                  clone=words(0x100038920, 2), fork=words(0x100038928, 3),
                  childpath=words(0x100038938, 2), startjob=words(0x100038a64, 23),
                  copy=words(worker, 3), jobload=words(worker + 16, 15),
                  parentok=words(0x100038938, 1), succeed=words(0x100038940, 2),
                  spawned=words(main + 0x1ec, 4), threadexit=words(0x100038b9c, 3),
                  cd=read(0x100012000, "<H")[0], ab=read(0x100012020, "<H")[0])
    for name, site in [("write", write + 8), ("wake", 0x100038c3c), ("thread", 0x100038ba4),
                       ("clone", 0x100038924)]:
        stub = main + size + 40 * sites.index(site)
        fields[name + "_stub"] = stub
        fields[name + "_words"] = words(stub, 10)
    return fields


def trace(work, f):
    gate, child, main = f["rat_gate"], f["worker"], f["main"]
    continuation, reply = 0x100038928, f["write"] + 12
    pcs = [gate, continuation, reply, child + 0x108, child + 0x208,
           main + 0x28c, main + 0x290, main + 0x2a0, main + 0x2c0]
    (work / "sites").write_text(json.dumps(pcs))
    shutil.copyfile(HERE / "trace_lldb.py", work / "trace_lldb.py")
    output = common.run("xcrun", "lldb", "--no-lldbinit", "--batch", work / "app",
                        "-o", "command script import trace_lldb.py",
                        "-o", "process launch -A false -i /dev/null -o stdout -e stderr",
                        "-o", "script print(lldb.process.GetState() == lldb.eStateExited and "
                        "lldb.process.GetExitStatus() == 0)", cwd=work, timeout=60,
                        env={**os.environ, "PYTHONDONTWRITEBYTECODE": "1"})
    if output.splitlines()[-1:] != ["True"] or "Traceback" in output or (work / "stdout").read_bytes():
        raise ValueError(output[-1500:])
    stops = [SimpleNamespace(**json.loads(line)) for line in (work / "samples").read_text().splitlines()]
    calls = [r for r in stops if r.pc == gate]
    spawn, = [r for r in calls if r.x8 == 220]
    prefix = calls[:calls.index(spawn)]
    if ([r.x8 for r in prefix[:5]] != [179, 163, 135, 134, 63]
            or any(r.x8 not in (222, 233, 215) for r in prefix[5:])
            or any(r.tid != spawn.tid for r in prefix) or (prefix[4].x0, prefix[4].x2) != (0, 1)
            or any(r.saved != r.x0 for r in calls) or len({r.slide for r in stops}) != 1):
        raise ValueError("unexpected gate history before clone or bad frame")
    print("gate requests up to clone", [r.x8 for r in prefix])
    return stops


def details(f, stops, work):
    gate, main, worker = f["rat_gate"], f["main"], f["worker"]
    spawn, = [r for r in stops if r.pc == gate and r.x8 == 220]
    continuation, reply = spawn.back, f["write"] + 12
    parent, = [r for r in stops if r.pc == continuation and r.tid == spawn.tid]
    child, = [r for r in stops if r.pc == continuation and r.tid != spawn.tid]
    if (continuation != 0x100038928 or not 0 < parent.x0 < 2**63 or child.x0 != 0
            or child.sp != spawn.x1 or spawn.target != worker + spawn.slide
            or any((r.x4, r.x5) != (spawn.x4, spawn.x5) for r in (parent, child))):
        raise ValueError("unexpected clone or child entry")
    rows = [r for r in stops[stops.index(spawn)+1:] if r.pc != continuation]
    expected = [gate, reply, worker + 0x108, worker + 0x208, gate, gate, gate, gate, reply,
                main + 0x28c, main + 0x290, main + 0x2a0, main + 0x2c0, gate, reply, gate]
    if ([r.pc for r in rows] != expected or any(r.tid != child.tid for r in rows[:7])
            or any(r.tid != parent.tid for r in rows[7:])):
        raise ValueError("missing or reordered debug stops")
    cd, cr, put, release, wake, final, ended, ab, ar, acquire, flag, got, saved, j, jr, exit_ = rows
    if ([r.x8 for r in rows if r.pc == gate] != [64, 98, 98, 93, 64, 64, 94]
            or any(r.x16 != child.x16 for r in (cd, wake, final, ended))
            or any(r.x16 != parent.x16 for r in (spawn, ab, j, exit_)) or child.x16 == parent.x16
            or any(r.back != reply or r.x0 != 2 for r in (cd, ab, j))
            or any(r.x1 != 129 or r.x2 != 0x7fffffff or r.back != 0x100038c40 for r in (wake, final))
            or ended.back != 0x100038ba8 or ended.x0 or exit_.back != f["call"] + 16
            or (cd.x2, ab.x2, j.x2, cr.x0, ar.x0, jr.x0) != (2, 2, 1, 2, 2, 1)):
        raise ValueError("wrong gate arguments, frames, resume addresses or replies")
    mode, done, result, claim, active, count = spawn.job
    if (mode != parent.sp + 40 or active != 1 or count != final.x0 or count != parent.sp + 48
            or not done == release.x0 == wake.x0 == acquire.x19 or release.x1 != 1 or flag.x9 != 1
            or not result == put.x3 == got.x9 or not put.x16 == got.x29 == saved.x29 == j.payload
            or not parent.sp == ab.sp == acquire.sp == saved.sp == j.sp or j.x1 != parent.sp + 64
            or cd.sp != child.sp - 192 or cd.x1 != 0x100012000 + spawn.slide
            or ab.x1 != 0x100012020 + spawn.slide or parent.x30 != main + 0x1ec + spawn.slide):
        raise ValueError("job, result, flag or buffer disagrees across the trace")
    f.update(slide=spawn.slide, pframe=parent.x16, cframe=child.x16,
             job=spawn.x4, descriptor=spawn.x5, target=spawn.target, psp=parent.sp,
             csp=child.sp, stackbase=spawn.x2, flag=done, result=result, claim=claim,
             parentreply=parent.x0, cloneflags=spawn.x0)
    print(f"slide {spawn.slide:#x}, gate {gate:#x}, clone {continuation - 4:#x}, child {worker:#x}")
    print(f"worker STRB {put.pc:#x}, STLR {release.pc:#x}, wake {wake.back - 4:#x} (98, 129)")
    print(f"parent LDAR {acquire.pc:#x}, result {got.x29}, status {exit_.x0}")
    return cd, ab, j, exit_, (work / "stderr").read_bytes()


def elaborate(kit, work, fields):
    specs = [runtime.module(work, fields), MAC / "proofs/Runtime.antt", HERE / "Threaded.antt"]
    out = entry.elaborate(kit, work, runtime.processor(work), specs)
    entry.modules(out, work / "modules", [ROOT + "checked"])


def replay(kit, work, sample):
    cd, ab, j, exit_, output = sample
    nat = writers.nat
    def write(actor, row):
        return writers.Write(actor, row.x0, row.x2, row.payload.to_bytes(row.x2, "little"))
    events = [write("worker", cd), "thread_exit", write("parent", ab), f"join {nat(j.payload)}",
              write("parent", j), f"(exit_group {nat(exit_.x0)})"]
    data = events[0].request + events[2].request + events[4].request
    numbers = " ".join(map(nat, [*data, exit_.x0]))
    trace, out = writers.log(events), writers.buf(output)
    proof = writers.witness(events, output, "normal")
    model = (writers.HERE / "Writers.core.antt").read_text() + (HERE / "Match.core.antt").read_text()
    trial = work / "live.core.antt"
    for control in (False, True):
        inputs = " ".join(map(nat, [*data[:4], 75, exit_.x0])) if control else numbers
        trial.write_text(model + f'''
"Threaded.observed" : "{ROOT}Path" {inputs}
"Threaded.observed" = "{ROOT}checked"
"Threaded.live" : Match {trace} {out}
"Threaded.live" = matches {numbers} {out} "Threaded.observed" {proof}
"Threaded.safe" : Stream nil normal {writers.buf(b"AB")} {writers.buf(b"CD")} {out}
"Threaded.safe" = safe {trace} {out} "Threaded.live"
''')
        done = subprocess.run([kit / "bin/antt-core", "--kernel", "new", "--allow-native-ext",
                               "nat,char,string", "-j", "3", "--show", "Threaded.live", "--show",
                               "Threaded.safe", "modules", trial.name], cwd=work, text=True,
                              capture_output=True, timeout=90)
        text = done.stdout + done.stderr
        if control:
            reason = rejected(done.returncode, text, "Threaded.observed")
            print("refused K instead of J at Threaded.observed", reason)
        elif (done.returncode or done.stdout.splitlines()[-1:] != ["passed"]
              or text.count("; axioms: none") != 2):
            raise ValueError(f"joint check failed: {text[-1200:]}")
        else:
            print("Threaded.live and Threaded.safe checked without axioms", repr(output))


def check(kit, work):
    native(kit / "bin/antt-core")
    build(kit, work)
    fields = observed(work)
    sample = details(fields, trace(work, fields), work)
    elaborate(kit, work, fields)
    replay(kit, work, sample)
    if digest(work / "app") != json.loads((HERE / "record.json").read_bytes())["inputs"]["output"]:
        raise ValueError("the signed file changed during checking")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--kit", required=True, type=Path)
    args = parser.parse_args()
    try:
        with tempfile.TemporaryDirectory() as work:
            check(args.kit.resolve(strict=True), Path(work).resolve())
    except (OSError, ValueError, common.Failed, subprocess.SubprocessError) as error:
        parser.exit(1, f"threaded: {error}\n")
