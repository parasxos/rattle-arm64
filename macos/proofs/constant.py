#!/usr/bin/env python3
# SPDX-License-Identifier: Apache-2.0
"""Check startup through the exit request in one pinned build, then observe its exit on Apple Silicon."""
import argparse
import json
from pathlib import Path
import struct
import subprocess
import tempfile

import entry
import runtime
from install import digest, native, rejected

HERE = Path(__file__).resolve().parent
PROJECT = HERE / "constant"
ROOT = entry.PREFIX + "Constant.answer"
TRIAL = "Constant.trial"


def build(kit, work):
    program, image, mir = work / "app", work / "image.elf", work / "app.mir"
    record = work / "record.json"
    # The default mode checks the application and requires existing library records.
    subprocess.run([kit / "bin/rattle-mac", PROJECT / "app.crates", "--record", record,
                    "--keep-image", image, "--keep-mir", mir, "-o", program], check=True)
    expected = json.loads((PROJECT / "record.json").read_bytes())
    if json.loads(record.read_bytes()) != expected:
        raise ValueError("the baseline build differs from constant/record.json")
    files = {"source/app": PROJECT / "main.rt", "verdict.mir": mir, "image": image,
             "output": program, "compiler": kit / "bin/rattle-host", "linker": kit / "bin/rattle-native",
             "checker": kit / "share/rattle/host/rattle-mac-check"}
    if {key: digest(path) for key, path in files.items()} != expected["inputs"]:
        raise ValueError("the files differ from the build record")
    print("checked MIR SHA256", digest(mir))
    return files


def match(program, expected):
    if digest(program) != expected:
        raise ValueError("Mach-O SHA256 differs from the checked baseline build")


def regenerate(kit, files):
    """Feed only the kept MIR to the baseline emitter. Compare the entire guest text."""
    emitter = kit / "share/rattle/host/rattle-emit"
    run = subprocess.run([emitter], input=files["verdict.mir"].read_bytes(), capture_output=True, check=True)
    lines = run.stdout.decode().splitlines()
    start = lines.index(".section __RTEXT,__text,regular,pure_instructions") + 1
    guest = lines[start:lines.index("L_stub0:", start)]
    image = files["image"].read_bytes()
    loads, size, _, _ = runtime.holds.image_of(image)
    # The assembly spells each SVC as a stub branch and a return label.
    expected, calls = [".p2align 2"], 0
    for offset in range(loads[1]["offset"], loads[1]["offset"] + size, 4):
        word, = struct.unpack_from("<I", image, offset)
        if word == 0xd4000001:
            expected.extend([f"b L_stub{calls}", f"L_back{calls}:"])
            calls += 1
        else:
            expected.append(f".long {word}")
    if guest != expected:
        raise ValueError("the baseline emitter did not reproduce the image's guest text")
    print("rattle-emit SHA256", digest(emitter))
    print(f"kept MIR reproduced {size // 4} guest words including {calls} translated calls")
    return size


def observed(files, size):
    """Read the whole startup and its four inline stubs from this Mach-O."""
    program = files["output"]
    fields = runtime.extract(files["image"], program, constant=True)
    data = program.read_bytes()
    segments, _ = runtime.holds.mach(data)

    def words(first, end):
        offset = runtime.holds.offset_of(segments, first, end - first)
        return struct.unpack_from(f"<{(end - first) // 4}I", data, offset)

    main = fields["main"]
    start = fields["base"] + fields["entry"]
    patch = main + 0x10c
    if start != main + 0x40 or fields["call"] != main + 0x280 or fields["stub"] != main + size + 160:
        raise ValueError("unexpected constant startup layout")
    # Keep the first patched branch separate for substitution in the claim.
    fields.update(argv=words(start, patch), sysinfo=words(patch, patch + 4)[0],
                  startup=words(patch + 4, fields["call"]), stubs=words(main + size, fields["stub"]))
    return fields


def control(work, files, fields, size):
    """Move the sysinfo branch back one instruction, then separately change 42 to 43."""
    program, image = files["output"], files["image"]
    args = ["0", str(size), str(fields["rat_gate"]), str(fields["key"])]
    subprocess.run([files["checker"], image, program, *args], check=True)
    print("rattle-mac-check accepted the baseline image and file")
    original = program.read_bytes()
    segments, _ = runtime.holds.mach(original)
    mutations = {}
    for name, position, expected, bit, diagnostic in (
        ("sysinfo", 0x10c, 0x14002559, 1, "code is wrong"),
        ("mov", 28, 0xd2800549, 32, "segments differ from the image"),
    ):
        offset = runtime.holds.offset_of(segments, fields["main"] + position, 4)
        if fields[name] != expected or struct.unpack_from("<I", original, offset)[0] != expected:
            raise ValueError(f"unexpected {name} instruction")
        data = bytearray(original)
        data[offset] ^= bit
        changed = work / f"changed-{name}"
        changed.write_bytes(data)
        try:
            match(changed, digest(program))
        except ValueError as error:
            print(f"refused changed {name} file:", error)
        else:
            raise ValueError("changed executable accepted")
        run = subprocess.run([files["checker"], image, changed, *args], capture_output=True, text=True)
        if run.returncode != 1 or diagnostic not in run.stderr:
            raise ValueError(f"expected a file mismatch, got {run}")
        print(run.stderr.strip())
        mutations[name], = struct.unpack_from("<I", changed.read_bytes(), offset)
    return mutations


def replay(kit, work, fields, mutations):
    inputs = [runtime.module(work, fields), HERE / "Runtime.antt", HERE / "Constant.antt"]
    out = entry.elaborate(kit, work, runtime.processor(work), inputs)
    entry.modules(out, work / "modules", [ROOT])
    checker = kit / "bin/antt-core"
    print("antt-core SHA256", digest(checker))
    proof = (PROJECT / "answer.core.antt").read_text()
    for name in (None, *mutations):
        test = work / "trial.core.antt"
        test.write_text(proof if name is None else proof.replace(str(fields[name]), str(mutations[name])))
        run = subprocess.run([checker, "--kernel", "new", "--allow-native-ext", "nat,char,string",
                              "-j", "3", "--show", TRIAL, "modules", test.name],
                             cwd=work, capture_output=True, text=True)
        if name is None:
            lines = run.stdout.splitlines()
            if (run.returncode or len(lines) < 7 or lines[-1] != "passed"
                    or lines[-3] != proof.splitlines()[0] or not lines[-2].endswith("; axioms: none")):
                raise ValueError(f"constant proof failed\n{run.stdout[-800:]}\n{run.stderr[-800:]}")
            # --show includes the entire transitive closure. Keep the summary and root.
            print("\n".join(lines[:4] + lines[-3:]))
        else:
            reason = rejected(run.returncode, run.stdout + run.stderr, TRIAL)
            print(f"refused {mutations[name]:#x} in place of {fields[name]:#x} at {TRIAL} ({reason})")
            print((run.stdout + run.stderr).strip().splitlines()[-1])


def check(kit, work, candidate):
    native(kit / "bin/antt-core")
    expected = json.loads((PROJECT / "record.json").read_bytes())["inputs"]["output"]
    if candidate:
        match(candidate, expected)
    files = build(kit, work)
    size = regenerate(kit, files)
    fields = observed(files, size)
    mutations = control(work, files, fields, size)
    replay(kit, work, fields, mutations)
    match(files["output"], expected)
    run = subprocess.run([files["output"]], capture_output=True, timeout=10)
    if run.returncode != 42 or run.stdout or run.stderr:
        raise ValueError(f"unexpected run: {run}")
    print("observed exit 42, no output. No Mac process theorem.")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--kit", required=True, type=Path)
    parser.add_argument("--match", type=Path, help="also require this file to have the pinned digest")
    args = parser.parse_args()
    try:
        with tempfile.TemporaryDirectory() as work:
            check(args.kit.resolve(strict=True), Path(work).resolve(), args.match)
    except (OSError, ValueError, subprocess.SubprocessError) as error:
        parser.exit(1, f"constant: {error}\n")
