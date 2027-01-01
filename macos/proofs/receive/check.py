#!/usr/bin/env python3
# SPDX-License-Identifier: Apache-2.0
"""Record one local recvfrom in a checked baseline build and check its thread turns."""
import argparse
import contextlib
import io
import json
from pathlib import Path
import re
import struct
import subprocess
import sys
import tempfile

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent))
import entry
import runtime
from install import digest, native, rejected

sys.path.insert(0, str(runtime.ARCH / "proofs/refinement/macrun"))
import check_outputs


def build(kit, work):
    image, app, mir, record = [work / name for name in ("app.elf", "app", "app.mir", "record.json")]
    subprocess.run([kit / "bin/rattle-mac", HERE / "app.crates", "--keep-image", image,
                    "--keep-mir", mir, "--record", record, "-o", app], check=True)
    expected = json.loads((HERE / "record.json").read_bytes())
    files = {"source/app": HERE / "main.rt", "verdict.mir": mir, "image": image,
             "output": app, "compiler": kit / "bin/rattle-host", "linker": kit / "bin/rattle-native",
             "checker": kit / "share/rattle/host/rattle-mac-check"}
    if (json.loads(record.read_bytes()) != expected or not expected["file_check"]
            or {key: digest(path) for key, path in files.items()} != expected["inputs"]):
        raise ValueError("the baseline build differs from receive/record.json")
    subprocess.run(["/usr/bin/codesign", "--verify", "--strict", app], check=True)
    print("MIR SHA256", digest(mir))
    fields = runtime.extract(image, app)
    elf = image.read_bytes()
    loads, size, _, _ = runtime.holds.image_of(elf)
    subprocess.run([files["checker"], image, app, "0", str(size), str(fields["rat_gate"]),
                    str(fields["key"])], check=True)
    print("codesign and rattle-mac-check accepted the baseline file")
    # Locate MOV X8,#207 then SVC #0 uniquely in guest text. runtime.extract
    # already matched each SVC to a branch and its own return stub.
    text = loads[1]
    code = elf[text["offset"]:text["offset"] + size]
    pair = struct.pack("<II", 0xd2800008 + 32 * 207, 0xd4000001)
    offset, = [i + 4 for i in range(0, size, 4) if code[i:i + 8] == pair]
    return app, fields["base"] + fields["entry"], fields["base"] + text["address"] + offset


def capture(work, app, start, site):
    loop = work / "loop"
    subprocess.run(["/usr/bin/clang", "-Wall", "-Wextra", "-Werror", HERE / "loop.c",
                    "-o", loop], check=True)
    # Stop at exec of the guest, then at entry and both sides of the patched call.
    commands = work / "capture.txt"
    sample = ('json.dumps([lldb.thread.GetThreadID(),reg("pc"),reg("x8"),'
              '[reg("x"+str(i)) for i in range(6)],mem(reg("x1"),2),mem(reg("x4"),128),'
              'mem(reg("x5"),4),mem(reg("pc"),4)])')
    commands.write_text(f"""settings set target.process.stop-on-exec true
run
breakpoint set --address {start:#x}
breakpoint set --address {site:#x}
breakpoint set --address {site+4:#x}
script import json
script def reg(name): return lldb.frame.FindRegister(name).unsigned
script def mem(address, size): return list(lldb.process.ReadMemory(address, size, lldb.SBError()))
continue
script print("ENTRY", json.dumps([lldb.thread.GetThreadID(), reg("pc")]))
continue
script print("BEFORE", {sample})
continue
script print("AFTER", {sample})
continue
""")
    run = subprocess.run(["/usr/bin/lldb", "--no-lldbinit", "--batch", "-s", commands,
                          "--", loop, app], capture_output=True, text=True, timeout=30)
    if run.returncode or not re.search(r"^Process \d+ exited with status = 42 ", run.stdout, re.M):
        raise ValueError(f"guest failed under LLDB\n{run.stdout[-900:]}\n{run.stderr[-500:]}")

    def read(name):
        line, = [line for line in run.stdout.splitlines() if line.startswith(name + " ")]
        return json.loads(line.split(" ", 1)[1])

    port, = re.findall(r"^port=(\d+)$", run.stdout, re.M)
    thread, entry_pc = read("ENTRY")
    before, pc, number, args, data, addr, length, branch = read("BEFORE")
    after, back, again, returned, new, source, written, resume = read("AFTER")
    binary = app.read_bytes()
    segments, _ = runtime.holds.mach(binary)
    at = runtime.holds.offset_of(segments, site, 8)
    if (entry_pc != start or not thread == before == after or pc != site or back != site + 4
            or bytes(branch + resume) != binary[at:at + 8] or args[1:] != returned[1:]
            or again != number or (args[0], args[2], args[3]) != (7, 2, 0)
            or digest(app) != json.loads((HERE / "record.json").read_bytes())["inputs"]["output"]):
        raise ValueError("wrong file, thread, instruction or arguments")
    fd, payload, count, flags, address, size = args
    print(f"thread {thread}, entry {entry_pc:#x}, patch {pc:#x}, resume {back:#x}, x8 {number}")
    print(f"fd {fd}, port {port}, payload {payload:#x}, address {address:#x}, length {size:#x}")
    print(f"ABC -> {bytes(new)!r}, source {source[:16]}, length {length} -> {written}, "
          f"x0 {returned[0]}, exit 42")
    fields = dict(entry=entry_pc, start=start, entry_id=thread, before_id=before, after_id=after,
        pc=pc, site=site, number=number, fd=fd, payload=payload,
        count=count, flags=flags, address=address, size=size, old_data=data, old_address=addr,
        old_size=length, back=back, result=returned[0], first=new[0], rest=new[1:],
        new_address=source, new_size=written, port=int(port))
    # Avoid printing 256 mostly empty source bytes twice.
    with contextlib.redirect_stdout(io.StringIO()):
        return runtime.module(work, fields)


def replay(kit, work):
    out, = work.glob("check_antt.*/out")
    prefix = "Rattle-macrun-specs.Trace."
    entry.modules(out, work / "modules", [prefix + "checked"])
    checker = kit / "bin/antt-core"
    print("antt-core SHA256", digest(checker))
    for first in (65, 67):
        trial = work / "trial.core.antt"
        trial.write_text(f'"Receive.trial" : "{prefix}Claim" (\\nat {first})\n'
                         f'"Receive.trial" = "{prefix}checked"\n')
        run = subprocess.run([checker, "--kernel", "new", "--allow-native-ext", "nat,char,string",
                              "-j", "3", "--show", "Receive.trial", "modules", trial.name],
                             cwd=work, capture_output=True, text=True)
        if first == 65:
            lines = run.stdout.splitlines()
            if (run.returncode or len(lines) < 3 or lines[-1] != "passed"
                    or lines[-3] != trial.read_text().splitlines()[0]
                    or not lines[-2].endswith("; axioms: none")):
                raise ValueError(f"receive proof failed\n{run.stdout[-800:]}\n{run.stderr[-800:]}")
            print("\n".join(lines[:4] + lines[-3:]))
        else:
            reason = rejected(run.returncode, run.stdout + run.stderr, "Receive.trial")
            print(f"refused CB in place of AB at Receive.trial ({reason})")


def check(kit, work):
    native(kit / "bin/antt-core")
    observation = capture(work, *build(kit, work))
    if check_outputs.main(["--kit", str(kit)], observation=observation):
        raise ValueError("the observed trace did not check")
    replay(kit, work)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--kit", required=True, type=Path)
    args = parser.parse_args()
    try:
        with tempfile.TemporaryDirectory() as work:
            check(args.kit.resolve(strict=True), Path(work).resolve())
    except (OSError, ValueError, subprocess.SubprocessError) as error:
        parser.exit(1, f"receive: {error}\n")
