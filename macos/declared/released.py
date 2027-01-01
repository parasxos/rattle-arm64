#!/usr/bin/env python3
# SPDX-License-Identifier: Apache-2.0
"""Replay conditional C calls using only the hosted compiler and proof records of Mac kit 0.4.2."""
import argparse
import hashlib
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys
import tempfile

HERE = Path(__file__).resolve().parent
# Pin the three installed manifests, including the hosted driver, compiler, sources and runtime.
MANIFESTS = {
    "SHA256SUMS": "be1017c4875e5ee369b72e5119510022969848a7a7cda0b1c30bfef251a73c86",
    "HOST.sha256": "df0494a3214ac913e1a7b7a7c0f087407a73523faace905f3ff458476a8a3784",
    "share/rattle/host/SHA256SUMS": "da81bde5dc529f8454f36781fa10a05a16fc3115333021f60bdc2612f016b906",
}
REFUSAL = ("error: unsupported C signature of `declared_bytes`: a macOS program declares up to eight "
           "integers or Booleans, and one or none back")
CONDITIONAL = "this verdict is conditional: the program's MIR keeps `main`'s contract if these axioms hold"
ORIGINAL = {"getpgid", "declared_widths", "declared_both", "declared_eight"}
RECORDS = "03d9ea12ca30d0b404ad847fc780e8c45b2a785dd47136e6e2a37e8553456fe9"
C_TYPES = {"bool": "bool", "usize": "uintptr_t", "isize": "intptr_t"}
for width in (8, 16, 32, 64):
    C_TYPES[f"u{width}"] = f"uint{width}_t"
    C_TYPES[f"i{width}"] = f"int{width}_t"


def need(condition, reason):
    if not condition:
        sys.exit(f"FAIL: {reason}")


def digest(path):
    with path.open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def release(kit):
    for name, wanted in MANIFESTS.items():
        manifest = kit / name
        need(digest(manifest) == wanted, f"{name} differs from Mac kit 0.4.2")
        subprocess.run(["shasum", "-c", "--quiet", manifest.name], cwd=manifest.parent, check=True)
    records = kit / "share/rattle/proofs/v1"
    need(records.is_dir(), "install the 0.4.2 proof records")
    # Each record lists its inputs and output hashes. Pin those too, independently of kit.json.
    manifests = sorted(records.glob("*/record.json"))
    need(hashlib.sha256(b"".join(p.read_bytes() for p in manifests)).hexdigest() == RECORDS,
         "logic or library proof records differ from Mac kit 0.4.2")
    print("0.4.2 source", (kit / "SOURCE").read_text().strip())
    print("rattle-host sha256", digest(kit / "bin/rattle-host"))
    print("library and logic records sha256", RECORDS, flush=True)


def one(kit, work):
    # Fresh process, no checkout driver or user cache. The installed verifier checks each
    # record's recipe, transitive inputs and output digests. Never rebuild a missing library.
    sys.path.insert(0, str(kit / "share/rattle/host"))
    import build
    import proof

    crates = build.roots(work / "project/app.crates")
    try:
        proof.verify(build.COMPILER, build.SHARE, crates, work, cache=work / "empty", reuse_only=True,
                     assuming=["--target", "aarch64-macos", "--baseline", "--axiom", "app"])
    except subprocess.CalledProcessError as error:
        sys.exit(error.returncode)


def extension(ty, src, dst):
    if ty in ("i64", "u64", "isize", "usize"):
        return [] if src == dst else [f"mov x{dst}, x{src}"]
    if ty == "bool":
        return [f"lsl x{dst}, x{src}, #63", f"lsr x{dst}, x{dst}, #63"]
    signed = {"i8": "sxtb", "i16": "sxth", "i32": "sxtw"}
    unsigned = {"u8": "uxtb", "u16": "uxth", "u32": "mov"}
    if ty in signed:
        return [f"{signed[ty]} x{dst}, w{src}"]
    need(ty in unsigned, f"unexpected scalar {ty}")
    return [f"{unsigned[ty]} w{dst}, w{src}"]


def body(args, result):
    """Calls.antt: Rattle's first six saved words, then the caller's stack. C takes x0..x7."""
    need(len(args) <= 8, "too many arguments")
    loads = []
    for i, ty in enumerate(args):
        loads.append(f"ldur x{i}, [x29, #{-160 + 8 * i}]" if i < 6 else f"ldr x{i}, [x29, #{16 + 8 * (i - 6)}]")
        loads.extend(extension(ty, i, i))
    return "\n".join(loads), "\n".join(extension(result, 0, 9))


def bodies(axioms, wanted, header):
    """Read resolved signatures, and reject any extra, duplicate or unrecognized axiom."""
    result = {}
    prototypes = ["#include <stdint.h>", "#include <stdbool.h>", "#include <unistd.h>"]
    blocks = axioms.split("\naxiom ")
    for block in blocks[1:]:
        match = re.match(r"app::(\w+), of the symbol `\1`\n    // Its type is `fn\(([^()]*)\) -> (\w+)`\.", block)
        need(match, f"unrecognized axiom {block.splitlines()[0]}")
        name, args, reply = match.groups()
        need(name not in result, f"duplicate axiom {name}")
        types = args.split(", ") if args else []
        result[name] = body(types, reply)
        params = ", ".join(C_TYPES[ty] for ty in types) or "void"
        prototypes.append(f"{C_TYPES[reply]} {name}({params});")
    need(result.keys() == wanted, f"expected {sorted(wanted)}, got {sorted(result)}")
    header.write_text("\n".join(prototypes) + "\n")
    return result


def check(kit, case, work):
    import words

    project = work / "project"
    bridge = case in ("bridge", "wrong-slice")
    slices = case in ("slices", "swapped")
    fixture = "scope/slices" if slices else "scope/bridge" if bridge else "assuming"
    shutil.copytree(HERE / fixture, project)
    source = project / "src/main.rt"
    if case == "swapped":
        before = source.read_text()
        need(before.count("declared_chunk(2, *a, *b)") == 1, "changed chunk call")
        source.write_text(before.replace("declared_chunk(2, *a, *b)", "declared_chunk(2, *b, *a)"))
    elif case == "wrong-slice":
        # The returned pointer and the call can agree while the pointer comes from another slice.
        before = source.read_text()
        need(before.count("xs.as_ptr()") == 1, "changed bridge")
        source.write_text(before.replace("xs.as_ptr()", 'b"wrong".as_ptr()'))
    elif case in ("pair", "bytes"):
        shutil.copyfile(HERE / "scope" / f"{case}.rt", source)
    print(f"\n{case}, source sha256 {digest(source)}", flush=True)
    done = subprocess.run([sys.executable, "-IB", __file__, kit, "--one", work],
                          capture_output=True, text=True, timeout=300)
    image = work / "assuming.out"
    record = work / "assuming.out.axioms"
    said = done.stderr
    need("Proof cache hit logic checked by packing" in said and said.count(" proved by packing") == 7, said)
    if case == "swapped":
        need(done.returncode == 1 and "Rattle theorem app" in said and "Rattle verdict app" not in said
             and "goal loop-tail-preserved" in said and "declared_bytes-loop-tail-preserved-goal" in said
             and not image.exists() and not record.exists(), said)
        print("control: swapped bytes refused when preserving the chunk invariant")
        return
    if case == "wrong-slice":
        need(done.returncode == 1 and "Rattle theorem app" in said and "Rattle verdict app" not in said
             and "(src.bridge).body ≡ relay" in said and "none (some (p.address, length xs))" in said
             and "arguments c p xs = refl" in said and not image.exists() and not record.exists(), said)
        print("control: pointer from a different slice refused at shape and arguments")
        return
    if case == "bytes":
        need(done.returncode == 1 and REFUSAL in said.splitlines() and "Rattle verdict app" in said
             and CONDITIONAL not in said and not image.exists() and not record.exists(), said)
        print(REFUSAL)
        return
    need(done.returncode == 0 and "no theorem covers this executable" in said, said)
    axioms = record.read_text()
    need(axioms.startswith(CONDITIONAL) and axioms in said and "Proof cache reused 7 of 7 crates" in said, said)
    print(axioms, end="")
    if bridge or slices:
        proofs = work / "app.theorem.cache/Rattle-app-crate-proofs.oantt"
        prefix = b"--@ interface "
        interface, = (line.removeprefix(prefix) for line in proofs.read_bytes().splitlines() if line.startswith(prefix))
        names = {item["spelling"] for item in json.loads(interface)["exports"] if item["pub"]}
    if slices:
        need("round_trip" in names, "missing byte recovery proof")
        need("pub safe fn declared_chunk(n: u8, a: u8, b: u8) -> u64\n"
             "        requires { n ≤ 2 }\n        ensures { result ≡ specs.word n a b };" in axioms,
             "changed chunk contract")
        print("checked chunk sequence and byte recovery for every byte slice")
    if bridge:
        need({"shape", "arguments"} <= names, "missing slice proofs")
        need("pub safe fn declared_pair(address: usize, length: usize) -> usize" in axioms
             and "ensures { result ≡ address - length };" in axioms, "changed foreign contract")
        print("checked shape and arguments against generated bridge MIR")
    pair = case == "pair" or bridge
    header = work / "signatures.h"
    symbols = {"declared_chunk"} if slices else {"declared_pair"} if pair else ORIGINAL
    adapters = bodies(axioms, symbols, header)
    if symbols == ORIGINAL:
        need(adapters == words.BODIES, "the resolved signatures disagree with the original adapter listing")
    provider = "scope/slices/chunk.c" if slices else "scope/pair.c" if pair else "callee.c"
    callee = work / "callee.o"
    subprocess.run(["xcrun", "clang", "-arch", "arm64", "-mmacosx-version-min=26.0", "-O1", "-Wall", "-Werror",
                    "-include", header, "-c", HERE / provider, "-o", callee], check=True)
    program = work / "program"
    link = kit / "libexec/rattle/compiler/backend/aarch64/macos/link.sh"
    subprocess.run(["/bin/sh", link, image, program], check=True,
                   env={**os.environ, "RATTLE_OBJECTS": str(callee), "RATTLE_LINKER": "apple"})
    expected = words.expected(work, adapters)
    places, found = words.compare(program, expected)
    for name, (args, reply) in adapters.items():
        print(f"{name}, {len(expected[name])} words match", args, "bl " + name, reply, sep="\n    ")
    if case == "linked":
        import boundary
        boundary.check(kit, work, program, axioms, places, found["declared_both"])
    child = subprocess.Popen([program], stdout=subprocess.PIPE, text=True, process_group=0)
    output = child.communicate(timeout=30)[0].splitlines()
    wanted = ["true true false"] if pair else [str(child.pid), "1004000000197", "true false false false", "12345678"]
    if slices:
        wanted = ["[0]", "[131327, 0]", "[147712, 196480, 88576]"]
    need((child.returncode, output) == (0, wanted), f"status {child.returncode}, expected {wanted}, got {output}")
    print("observed", *output)
    # A wrong argument source must be visible even when C has no access to the pointed-to bytes.
    if pair:
        index = len(words.SAVE.splitlines())
        start = found["declared_pair"]
        at = start + 4 * index
        # LDUR encodes its byte offset at bit 12. Advance by one word, keeping x0.
        changed = words.edited(program, work / "edited", at, places[at] + (8 << 12))
        try:
            words.compare(changed, expected)
        except words.common.Failed as failure:
            need(str(failure).startswith(f"declared_pair: word {index} at"), failure)
            print("control: loaded length instead of address:", failure)
        else:
            sys.exit("FAIL: accepted a load from the wrong slot")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("kit", type=Path)
    parser.add_argument("--case", choices=("original", "pair", "bytes", "bridge", "slices", "linked"))
    parser.add_argument("--one", type=Path, help=argparse.SUPPRESS)
    args = parser.parse_args()
    kit = args.kit.resolve(strict=True)
    if args.one:
        return one(kit, args.one)
    release(kit)
    cases = [args.case] if args.case else ["original", "pair", "bytes", "bridge", "slices"]
    if "bridge" in cases:
        cases.append("wrong-slice")
    if "slices" in cases:
        cases.append("swapped")
    for case in cases:
        with tempfile.TemporaryDirectory(prefix="declared-") as tmp:
            check(kit, case, Path(tmp).resolve())
    print("PASS")


if __name__ == "__main__":
    main()
