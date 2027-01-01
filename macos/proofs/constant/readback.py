#!/usr/bin/env python3
# SPDX-License-Identifier: Apache-2.0
"""Recover the recorded constant witness from the final signed Mach-O alone."""
import argparse
import ast
from contextlib import redirect_stdout
from hashlib import sha256
import json
from pathlib import Path
import struct
import sys
import tempfile

HERE = Path(__file__).resolve().parent
WC = HERE.parents[2] / "arm64-evidence/wc"
sys.path[:0] = [str(WC / "macho"), str(WC / "relax")]
import holds
import signature


def tables(data):
    """The native writer's section headers and unslid symbol values."""
    at = 32
    sections, names = {}, {}
    for _ in range(holds.number(data, 16, 4)):
        cmd, size = struct.unpack_from("<II", data, at)
        if cmd == 0x19:
            for i in range(holds.number(data, at + 64, 4)):
                name, segment, addr, span = struct.unpack_from("<16s16sQQ", data, at + 72 + 80 * i)
                sections[segment.rstrip(b"\0"), name.rstrip(b"\0")] = addr, span
        if cmd == 2:
            table, count, strings, length = struct.unpack_from("<4I", data, at + 8)
            for i in range(count):
                key, value = struct.unpack_from("<I4xQ", data, table + 16 * i)
                start = strings + key
                names[data[start:data.index(b"\0", start, strings + length)]] = value
        at += size
    return sections, names


def observed(data):
    """The first BL to main ends startup. Its fifth stub handles exit_group."""
    segments, entry_pointer = holds.mach(data)
    sections, names = tables(data)

    def read(pc, fmt):
        return struct.unpack_from(fmt, data, holds.offset_of(segments, pc, struct.calcsize(fmt)))

    def words(pc, end):
        return list(read(pc, f"<{(end - pc) // 4}I"))

    start, = read(entry_pointer, "<Q")
    enter = names[b"_rat_enter"]
    base, entry = holds.launch_target(data, segments, start)
    meta, length = sections[b"__TEXT", b"__rmeta"]
    distance, gate_delta, key_delta = read(meta, "<QII")
    main, size = sections[b"__RTEXT", b"__text"]
    if (length != 16 or distance != entry or base != segments["__RRO"]["address"]
            or main != segments["__RTEXT"]["address"] or enter + 16 != start):
        raise ValueError("unexpected launcher layout")

    # Recover the guest boundary and the patch PCs from B targets and return addresses.
    sites = []
    call = None
    for pc in range(base + entry, main + size, 4):
        word, = read(pc, "<I")
        target = pc + 4 * ((word & 0x3ffffff) - ((word >> 25 & 1) << 26))
        if word >> 26 == 0x25 and target == main and call is None:
            call = pc
        if (word >> 26 == 5 and main <= target <= main + size - 40
                and holds.stub_holds(data, segments, target, pc + 4)):
            sites.append((pc, target))
    if len(sites) != 22:
        raise ValueError("expected 22 patched call sites")
    patch, first = sites[0]
    site, stub = sites[4]
    if (call is None or call + 12 != site or first + 40 * len(sites) != main + size
            or any(addr != first + 40 * i for i, (_, addr) in enumerate(sites))):
        raise ValueError("unexpected startup or inline stubs")
    fields = dict(enter=enter, start=start, meta=meta, distance=distance, base=base, entry=entry,
                  site=site, patch=read(site, "<I")[0], stub=stub, gate_delta=gate_delta,
                  key_delta=key_delta, key=names[b"_rat_key_offset"], rat_gate=names[b"_rat_gate"],
                  rat_resume=names[b"_rat_resume"], trampoline=words(enter, start),
                  launcher=words(start, start + 24), words=words(stub, stub + 40), call=call,
                  bl=read(call, "<I")[0], main=main, head=words(main, main + 20),
                  stack=read(main + 24, "<I")[0], mov=read(main + 28, "<I")[0],
                  tail=words(main + 32, main + 52), exit=words(call + 4, site + 4),
                  argv=words(base + entry, patch), sysinfo=read(patch, "<I")[0],
                  startup=words(patch + 4, call), stubs=words(first, stub),
                  emitted=words(main + 28, main + 52))
    return fields, holds.offset_of(segments, main + 28, 4)


def match(data):
    fields, mov = observed(data)
    transcript = (HERE / "check.txt").read_text().splitlines()
    start, = [i for i, line in enumerate(transcript) if line.startswith("enter ")]
    end, = [i for i, line in enumerate(transcript) if line.startswith("other ")]
    expected = {key: ast.literal_eval(value) for key, value in
                (line.split(" ", 1) for line in transcript[start:end])}
    inputs = json.loads((HERE / "record.json").read_bytes())["inputs"]
    mir = bytes(expected.pop("mir"))
    trial = transcript.index((HERE / "answer.core.antt").read_text().splitlines()[0])
    if (sha256(mir).hexdigest() != inputs["verdict.mir"]
            or "Mach-O SHA256 " + inputs["output"] not in transcript
            or not transcript[trial + 1].endswith("axioms: none") or transcript[trial + 2] != "passed"):
        raise ValueError("unexpected constant proof transcript")
    if fields != expected:
        raise ValueError("file observations differ from the checked witness")
    return fields, mov


def verify(data):
    expected = json.loads((HERE / "record.json").read_bytes())["inputs"]["output"]
    if sha256(data).hexdigest() != expected:
        raise ValueError("signed file differs from the constant build")
    signature.check(data)
    return match(data)


def controls(data, mov):
    # Exercise the byte checks independently too, so the digest cannot mask a bad reader.
    with tempfile.TemporaryDirectory() as work:
        path = Path(work) / "copy"
        for name, pos, bit, check, reason in (
                ("load 43", mov, 32, match, "observations differ"),
                ("page hash", len(data) - 1, 1, signature.check, "hashes are not those"),
                ("identifier", data.rindex(b"rattle-native\0"), 1, signature.check, "identifier is not")):
            path.write_bytes(data)
            with path.open("r+b") as stream:
                stream.seek(pos)
                stream.write(bytes([data[pos] ^ bit]))
            changed = path.read_bytes()
            for test, error in ((verify, "signed file differs"), (check, reason)):
                try:
                    with redirect_stdout(None):
                        test(changed)
                except ValueError as exc:
                    if error not in str(exc):
                        raise
                else:
                    raise ValueError(f"accepted changed {name}")
            reader = "witness comparison" if check is match else "signature reader"
            print(f"refused changed {name} at file offset {pos:#x} by digest and {reader}")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("program", type=Path)
    parser.add_argument("--controls", action="store_true")
    args = parser.parse_args()
    try:
        snapshot = args.program.read_bytes()
        fields, mov = verify(snapshot)
        print(f"{len(snapshot)} bytes, SHA256 {sha256(snapshot).hexdigest()}")
        print("recorded kernel transcript SHA256", sha256((HERE / "check.txt").read_bytes()).hexdigest())
        print(f"{len(fields)} fields match the recorded Constant.trial, including {len(fields['emitted'])} emitted words")
        print(f"entry {fields['base'] + fields['entry']:#x}, main {fields['main']:#x}, gate {fields['rat_gate']:#x}")
        if args.controls:
            controls(snapshot, mov)
    except (OSError, ValueError, KeyError, IndexError, struct.error) as error:
        parser.exit(1, f"readback: {error}\n")
