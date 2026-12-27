#!/usr/bin/env python3
# SPDX-License-Identifier: Apache-2.0
"""Alter one bit at a time in linked Mac programs, and see what macos/validate.py says.

    flips.py [OUT]           all pairs, writes OUT/results.json and OUT/misses.tsv
    flips.py --replay LINE   one line of misses.tsv again, with everything about it

It needs the Python packages unicorn 2.1.4 and capstone 5.0.9, and no Mac.
Altered copies stay in a temporary folder and only ever run in machine.py.
"""

import argparse
from bisect import bisect_right
from collections import Counter
import csv
from functools import cache
import hashlib
import json
import lzma
from multiprocessing import Pool
import os
from pathlib import Path
import random
import re
import struct
import sys
import tempfile

sys.dont_write_bytecode = True
HERE = Path(__file__).resolve().parent
sys.path[:0] = [str(HERE.parents[1] / "macos"), str(HERE)]
import capstone
import validate
from machine import Case, Image, Machine
from twins import Twins

SEED = 2718
PAIRS = ("cat-quick", "cat-o3", "app-quick", "app-o3")
COMPARED = 4000  # altered bits per pair in the code that the check compares
OTHER = 250     # and in every other part of the file
TEXT = bytes(range(256)) * 40
READ, WRITE, MAP, EINTR, EIO, ENOMEM = 63, 64, 222, 4, 5, 12
CASES = {
    "cat": {"text": Case(given=TEXT), "nothing": Case(), "pieces": Case(given=TEXT[:300], chunk=7),
            "read fails": Case(given=TEXT, failing={(READ, 1): EIO}),
            "write fails": Case(given=TEXT, failing={(WRITE, 1): EIO}),
            "interrupted": Case(given=TEXT, failing={(READ, 1): EINTR, (WRITE, 1): EINTR})},
    "app": {"7": Case(("7",)), "0": Case(("0",)), "largest": Case(("4294967295",)), "pieces": Case(("12345",), chunk=5),
            "no number": Case(("x",)), "no argument": Case(), "no memory": Case(("7",), failing={(MAP, 0): ENOMEM}),
            "write fails": Case(("7",), failing={(WRITE, 2): EIO})},
}
# The parts of the file, and whether validate.py says that it leaves them out.
PARTS = ("compared functions", "functions with a system call", "functions that share a name", "between functions",
         "system call stubs", "read-only data", "variables", "runtime gate", "runtime C code", "rest of the file")
CODE = (0, 1, 2, 4, 7)
RUN = range(8)  # those that machine.py has as they are in the file


def digest(data):
    return hashlib.sha256(data).hexdigest()


def disassemble(word):
    reader = capstone.Cs(capstone.CS_ARCH_ARM64, capstone.CS_MODE_LITTLE_ENDIAN)
    found = (f"{it.mnemonic} {it.op_str}".strip() for it in reader.disasm(struct.pack("<I", word), 0))
    return next(found, "no instruction")


class Pair:
    """A Linux file, the Mac program made of it, and what is where in the program."""

    def __init__(self, name):
        self.name, self.program = name, name.partition("-")[0]
        self.elf, self.mac = (lzma.decompress((HERE / f"pairs/{name}.{kind}.xz").read_bytes())
                              for kind in ("elf", "mac"))
        self.image = image = Image(self.mac)
        self.base = image.symbols["_rat_image"]
        self.functions = list(validate._functions(self.elf))
        count = Counter(it[0] for it in self.functions)
        self.names, self.spans, calls = [], [], 0
        text = next(start for segment, section, start, _, _ in image.sections if segment == "__RTEXT")
        for label, address, size, at in self.functions:
            words = struct.unpack_from(f"<{size // 4}I", self.elf, at)
            made = sum(word & 0xffe0001f == 0xd4000001 for word in words)
            calls += made
            part = 1 if made else 2 if count[label] > 1 else 0
            if not part:
                self.names.append(label)
            self.spans.append((image.offset(self.base + address), size, part, label))
        code, = [it for it in elf_sections(self.elf) if it[1] == 1 and it[2] & 4]
        code_end = self.base + code[3] + code[5]
        self.cover(text, code_end - text, 3, "")
        # Ten instructions for each call, after the code or in a section of their own.
        stubs = next((start for _, section, start, _, _ in image.sections if section == "__rat_stubs"), code_end)
        self.cover(stubs, 40 * calls, 4, "")
        gate, gate_end = image.symbols["_rat_gate"], image.symbols["_rat_enter"] + 16
        self.spans.append((image.offset(gate), gate_end - gate, 7, "gate.s"))
        for segment, section, start, size, place in image.sections:
            part = {"__RRO": 5, "__RDATA": 6}.get(segment, 8 if (segment, section) == ("__TEXT", "__text") else 9)
            if place and segment != "__RTEXT":
                self.cover(start, size, part, f"{segment},{section}")
        self.gaps(0, len(self.mac), 9, "headers, padding, links and signature")
        self.spans.sort()
        self.starts = [it[0] for it in self.spans]
        self.machine = Machine(image, self.base + struct.unpack_from("<Q", self.elf, 24)[0])

    def cover(self, address, size, part, label):
        """Gives the bytes of this range that nothing has yet to `part`."""
        at = self.image.offset(address) if size else 0
        self.gaps(at, at + size, part, label)

    def gaps(self, at, end, part, label):
        """The same for offsets in the file."""
        found = []
        for start, size, _, _ in sorted(self.spans):
            if start + size <= at or start >= end:
                continue
            if at < start:
                found.append((at, start - at, part, label))
            at = max(at, start + size)
        if at < end:
            found.append((at, end - at, part, label))
        self.spans += found

    def where(self, offset):
        return self.spans[bisect_right(self.starts, offset) - 1]

    def sizes(self):
        sizes = [0] * len(PARTS)
        for _, size, part, _ in self.spans:
            sizes[part] += size
        assert sum(sizes) == len(self.mac)
        return sizes

    def address(self, offset):
        for name, start, _, place, held, _ in self.image.segments:
            if place <= offset < place + held and name != "__LINKEDIT":
                return start + offset - place
        return None

    def cases(self):
        return CASES[self.program]

    @cache
    def originals(self):
        """What the unaltered program does in each case, the bytes it runs or loads, and how long it takes."""
        found = {}
        for name, case in self.cases().items():
            visited, loads = Counter(), set()
            outcome = self.machine.run(self.mac, case, visit=lambda at: visited.update((at,)),
                                       read=lambda at, size: loads.add((at, size)))
            reached = {at + i for at in visited for i in range(4)} | {at + i for at, size in loads for i in range(size)}
            found[name] = outcome, reached, sum(visited.values())
        return found


def elf_sections(data):
    offset, = struct.unpack_from("<Q", data, 40)
    count, = struct.unpack_from("<H", data, 60)
    return [struct.unpack_from("<IIQQQQIIQQ", data, offset + 64 * i) for i in range(count)]


pair = cache(Pair)


@cache
def twins():
    return Twins(SEED)


def verdict(it, elf, mac, folder):
    """Why the check refuses these two files, asked for every function that it can compare. None if it passes them."""
    paths = [folder / f"{os.getpid()}.{kind}" for kind in ("elf", "mac")]
    for path, data in zip(paths, (elf, mac)):
        path.write_bytes(data)
    try:
        validate.check(*paths, it.names)
    except ValueError as error:
        return str(error)
    except Exception as error:  # Ends the program with a traceback, so nobody takes it for a pass.
        return f"crash: {type(error).__name__}"
    return None


def effect(it, mac, offset, before, after, part):
    """(kind, case, what differs) of an altered program."""
    address, is_code = it.address(offset), part in CODE
    alike = twins().compare(before, after) if is_code else "other"
    if alike == "same":
        return "equivalent", "", ""
    if part not in RUN:
        return "unknown", "", "not run here"
    is_reached = False
    for name, (outcome, reached, steps) in it.originals().items():
        if address not in reached:
            continue  # This run is over before the bit could matter.
        is_reached = True
        new = it.machine.run(mac, it.cases()[name], 4 * steps + 100_000, changed=address & -4 if is_code else None)
        difference = outcome.difference(new)
        if difference:
            return "differs", name, f"{difference}: {getattr(new, difference)}"
    if not is_reached:
        return "unknown", "", "not reached"
    return "unknown", "", "only the order differs" if alike == "order" else "no difference seen"


def trial(job):
    name, offset, bit, folder = job
    it = pair(name)
    start, _, part, label = it.where(offset)
    mac = bytearray(it.mac)
    mac[offset] ^= 1 << bit
    at = offset & -4
    before, after = (struct.unpack_from("<I", data, at)[0] for data in (it.mac, mac))
    refusal = verdict(it, it.elf, mac, Path(folder))
    kind, case, what = effect(it, mac, offset, before, after, part)
    return {"pair": name, "offset": offset, "bit": bit, "part": part, "label": label, "in": at - start,
            "before": before, "after": after, "refusal": refusal, "effect": kind, "case": case, "what": what}


def sample(it, rng):
    """Bits of the file, drawn evenly within each part and none twice."""
    for part in range(len(PARTS)):
        spans = [(start, size) for start, size, which, _ in it.spans if which == part]
        total = 8 * sum(size for _, size in spans)
        for number in sorted(rng.sample(range(total), min(total, OTHER if part else COMPARED))):
            for start, size in spans:
                if number < 8 * size:
                    yield start + number // 8, number % 8
                    break
                number -= 8 * size


def altered_links(it, rng, folder):
    """Bits of the Linux file, which the check takes as its reference. The Mac program stays as it is."""
    asked = {label: (address, size) for label, address, size, _ in it.functions if label in set(it.names)}
    table, = [row for row in elf_sections(it.elf) if row[1] == 2]
    names = elf_sections(it.elf)[table[6]]
    headers, = struct.unpack_from("<Q", it.elf, 40)
    parts = {"compared functions": [(at, size) for label, _, size, at in it.functions if label in asked],
             "their symbols": [(at, 24) for at in range(table[4], table[4] + table[5], 24)
                               if symbol_name(it.elf, names, at) in asked],
             "section headers": [(headers, len(elf_sections(it.elf)) * 64)]}
    found = {}
    for part, spans in parts.items():
        count, wrong = Counter(), []
        for number in rng.sample(range(8 * sum(size for _, size in spans)), OTHER):
            for start, size in spans:
                if number < 8 * size:
                    break
                number -= 8 * size
            data = bytearray(it.elf)
            data[start + number // 8] ^= 1 << number % 8
            if verdict(it, data, it.mac, folder):
                count["refused"] += 1
                continue
            compared = {label: (address, size) for label, address, size, _ in validate._functions(bytes(data))
                        if label in asked}
            if compared == asked:
                count["passed, same code compared"] += 1
            else:
                count["passed, other code compared"] += 1
                label = next(label for label in asked if compared[label] != asked[label])
                wrong.append({"offset": start + number // 8, "bit": number % 8, "function": label,
                              "asked": asked[label], "compared": compared[label]})
        found[part] = {**count, "examples": wrong}
    return found


def symbol_name(elf, names, at):
    start = names[4] + struct.unpack_from("<I", elf, at)[0]
    return elf[start:elf.index(b"\0", start)].decode()


FIELDS = ("pair", "offset", "bit", "part", "function", "at", "before", "after", "was", "became", "case", "difference")


def row(found):
    is_code = found["part"] in CODE
    return {"pair": found["pair"], "offset": hex(found["offset"]), "bit": found["bit"], "part": PARTS[found["part"]],
            "function": found["label"], "at": hex(found["in"]), "before": f"{found['before']:08x}",
            "after": f"{found['after']:08x}", "was": disassemble(found["before"]) if is_code else "",
            "became": disassemble(found["after"]) if is_code else "", "case": found["case"], "difference": found["what"]}


def summary(it, trials):
    parts = []
    for part, size in enumerate(it.sizes()):
        mine = [found for found in trials if found["part"] == part]
        refused = [found for found in mine if found["refusal"]]
        # The refusal has to name the word that was altered.
        placed = sum(found["refusal"] == f"{found['label']}+{found['in']:#x} differs in Mac image" for found in refused)
        parts.append({"part": PARTS[part], "bytes": size, "altered": len(mine), "refused": len(refused),
                      "refused_at_the_word": placed,
                      **{f"{state}_{kind}": sum(found["effect"] == kind for found in group)
                         for state, group in (("refused", refused), ("passed", [it for it in mine if not it["refusal"]]))
                         for kind in ("equivalent", "differs", "unknown")},
                      "unknown": dict(Counter(found["what"] for found in mine if found["effect"] == "unknown"))})
    crates = Counter()
    for label, _, size, _ in it.functions:
        owner = label.partition("::")[0] if "::" in label else "compiler"
        crates["application" if owner in ("cat", "app", "kernels") else owner if owner == "compiler" else "library"] += size
    return {"elf": digest(it.elf), "mac": digest(it.mac), "functions": len(it.functions), "compared": len(it.names),
            "function_bytes": dict(crates), "parts": parts}


def show(results):
    for name, about in results["pairs"].items():
        print(f"\n{name}: {about['compared']} of {about['functions']} functions compared")
        print(f"{'part':34} {'bytes':>9} {'altered':>8} {'refused':>8} | "
              f"passed: {'equivalent':>10} {'differs':>8} {'unknown':>8}")
        for it in about["parts"]:
            print(f"{it['part']:34} {it['bytes']:9,} {it['altered']:8} {it['refused']:8} | "
                  f"{it['passed_equivalent']:18} {it['passed_differs']:8} {it['passed_unknown']:8}")


def measure(options):
    options.out.mkdir(parents=True, exist_ok=True)
    results, misses = {"seed": SEED, "pairs": {}}, []
    for name in options.only:
        it = pair(name)
        rng = random.Random(f"{SEED} {name}")
        with tempfile.TemporaryDirectory() as folder, Pool(initializer=os.nice, initargs=(5,)) as pool:
            jobs = [(name, offset, bit, folder) for offset, bit in sample(it, rng)]
            trials = pool.map(trial, jobs, chunksize=8)
            about = summary(it, trials) | {"altered_linux_file": altered_links(it, rng, Path(folder))}
        about["cases"] = {case: {"outcome": vars(outcome), "instructions": steps}
                          for case, (outcome, _, steps) in it.originals().items()}
        results["pairs"][name] = about
        misses += [row(found) for found in trials if not found["refusal"] and found["effect"] == "differs"]
    (options.out / "results.json").write_text(json.dumps(results, indent=1) + "\n")
    with (options.out / "misses.tsv").open("w", newline="") as file:
        writer = csv.DictWriter(file, FIELDS, delimiter="\t", lineterminator="\n")
        writer.writeheader()
        writer.writerows(misses)
    show(results)
    inside = [it for it in misses if it["part"] == PARTS[0]]
    print(f"\n{len(misses)} misses, {len(inside)} of them inside a function that was compared")
    return bool(inside)


def replay(number):
    with (HERE / "misses.tsv").open(newline="") as file:
        wanted = list(csv.DictReader(file, delimiter="\t"))[number - 2]
    with tempfile.TemporaryDirectory() as folder:
        found = trial((wanted["pair"], int(wanted["offset"], 16), int(wanted["bit"]), folder))
    again = {key: str(value) for key, value in row(found).items()}
    for key, value in again.items():
        print(f"{key:11} {value}")
    outcome = pair(wanted["pair"]).originals()[found["case"]][0]
    print(f"unaltered   {outcome}\nvalidate.py {found['refusal'] or 'PASS'}")
    return again != wanted


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("out", type=Path, nargs="?", default=HERE)
    parser.add_argument("--only", nargs="+", choices=PAIRS, default=PAIRS)
    parser.add_argument("--replay", type=int, metavar="LINE", help="a line of misses.tsv, whose first is the header")
    options = parser.parse_args()
    return replay(options.replay) if options.replay else measure(options)


if __name__ == "__main__":
    sys.exit(main())
