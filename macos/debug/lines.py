#!/usr/bin/env python3
# SPDX-License-Identifier: Apache-2.0
"""Generate a sparse LLDB call-site map for a standalone checked Rattle build."""
import argparse
from collections import Counter
import hashlib
import json
from pathlib import Path
import re
import struct
import subprocess
import sys

HERE = Path(__file__).resolve().parent
sys.path[:0] = [str(HERE.parent), str(HERE.parent / "trace")]
import macho
import sources
import validate


def source_line(code, bounds, caller, callee):
    """Only a single, simple, unqualified call spelling inside the body."""
    name = caller.split("::")[1]
    if name not in bounds:
        return None
    first, decl, brace, end = bounds[name]
    if re.search(r"#\s*\[\s*cfg|\bfn\b", code[first:decl] + code[brace:end]):
        return None
    leaf = callee.split("::")[1]
    matches = list(re.finditer(rf"\b{re.escape(leaf)}\s*\(", code[brace:end]))
    if len(matches) != 1:
        return None
    at = brace + matches[0].start()
    if code[:at].rstrip().endswith((".", ":")):
        return None
    return code.count("\n", 0, at) + 1


def branches(start, code):
    """BL uses a signed imm26 in words, relative to this instruction's PC."""
    for i, (word,) in enumerate(struct.iter_unpack("<I", code)):
        if word >> 26 == 0b100101:
            pc = start + i * 4
            offset = (word & 0x1ffffff) - (word & 0x2000000)
            yield pc, pc + 4 * offset


def call_chain(edges, caller, callee, optimized):
    # For optimization, infer only a unique chain of incoming MIR calls.
    # An absent standalone body alone does not establish inlining.
    chain = []
    while callee != caller:
        if callee in chain:
            return []
        chain.append(callee)
        parents = [name for name, calls in edges.items() for target in calls if target == callee]
        if not optimized:
            return [caller, callee] if parents.count(caller) == 1 else []
        if len(parents) != 1:
            return []
        callee = parents[0]
    return [caller, *reversed(chain)]


def locations(text, edges, frames, optimized):
    code, bounds = sources.masked(text), sources.declarations(text)
    rows = []
    for frame in frames:
        name = frame["name"]
        calls = frame["calls"]
        counts = Counter(target for _, target in calls)
        for pc, target in calls:
            if counts[target] != 1:
                continue
            chain = call_chain(edges, name, target, optimized)
            sites = []
            for caller, callee in zip(chain, chain[1:]):
                line = source_line(code, bounds, caller, callee)
                if line is None:
                    break
                sites.append({"caller": caller, "line": line, "callee": callee})
            else:
                if sites:
                    rows.append({"pc": pc, "sites": sites})
    return rows


def linked_frames(program, image, names):
    symbols = [(name, va, size) for name, va, size in validate.symbols(image) if name in names]
    if not symbols:
        return []
    offsets = validate.check(image, program, [name for name, _, _ in symbols])
    segments, _ = macho.layout(program, 2)
    anchor = segments["__RRO"][0]
    targets = {anchor + va: name for name, va, _ in symbols}
    if len(targets) != len(symbols):
        raise ValueError("ambiguous app function address")
    frames = []
    with program.open("rb") as stream:
        for name, va, size in symbols:
            start = anchor + va
            stream.seek(offsets[name])
            calls = [(pc, targets[to]) for pc, to in branches(start, stream.read(size)) if to in targets]
            frames.append({"name": name, "start": start, "end": start + size, "calls": calls})
    return frames


def generate(source, program):
    image, mir, record = (Path(str(program) + ext) for ext in (".elf", ".mir", ".json"))
    data = json.loads(record.read_text())
    hashes = data["inputs"]
    level = data["level"]
    if level not in ("baseline", "quick", "o3") or data["fallbacks"]:
        raise ValueError("expected a known build level without fallbacks")
    if {key for key in hashes if key.startswith("source/")} != {"source/app"}:
        raise ValueError("expected a standalone app")
    paths = {"source/app": source, "output": program, "image": image, "verdict.mir": mir}

    def check():
        for key, path in paths.items():
            if hashlib.sha256(path.read_bytes()).hexdigest() != hashes[key]:
                raise ValueError(f"{key} does not match the record")

    check()
    text = source.read_bytes().decode()
    edges = json.loads(subprocess.check_output(["node", HERE / "calls.mjs", mir], timeout=30))
    names = {"app::" + name for name in sources.declarations(text)} & edges.keys()
    frames = linked_frames(program, image, names)
    rows = locations(text, edges, frames, level != "baseline")
    check()
    return {"source": str(source), "source_sha256": hashes["source/app"],
            "program_sha256": hashes["output"], "level": level, "frames": frames, "rows": rows,
            "absent": sorted(names - {frame["name"] for frame in frames})}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("source", type=Path)
    parser.add_argument("program", type=Path)
    args = parser.parse_args()
    try:
        program = args.program.resolve(strict=True)
        result = generate(args.source.resolve(strict=True), program)
        path = Path(str(program) + ".lines.json")
        with path.open("x") as stream:
            json.dump(result, stream, indent=2)
            stream.write("\n")
        print(f"{path}: {len(result['rows'])} call sites, {result['level']}, local values unavailable")
        for row in result["rows"]:
            for i, site in enumerate(row["sites"]):
                kind = "inlined (inferred)" if i else "physical"
                print(f"{row['pc']:#x}  {kind} {site['caller']}:{site['line']} calls {site['callee']}")
        for name in result["absent"]:
            print(f"{name}: no standalone frame, possibly inlined or removed")
    except (OSError, KeyError, ValueError, TypeError, subprocess.SubprocessError) as error:
        parser.exit(1, f"lines: {error}\n")


if __name__ == "__main__":
    main()
