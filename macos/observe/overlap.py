#!/usr/bin/env python3
# SPDX-License-Identifier: Apache-2.0
"""Build overlap.rt on an Apple Silicon Mac and check its linked memory accesses."""

import argparse
from dataclasses import dataclass, field
from pathlib import Path
import sys

import common
from common import need
import ordering

EVIDENCE = common.ROOT / "arm64-evidence"
sys.path[:0] = [str(EVIDENCE / "atomics"), str(EVIDENCE / "wc/relax")]
import holds  # noqa: E402
import linux  # noqa: E402

SOURCE = Path(__file__).with_suffix(".rt")
WIDE = 0x1122334455667788
EXPECTED = f"5 5 {WIDE}\n105 9 {WIDE} {WIDE >> 32}\n"
SEED = 109


@dataclass
class Call:
    thread: int
    name: str
    args: tuple
    back: int
    steps: list = field(default_factory=list)
    accesses: list = field(default_factory=list)
    operands: dict = field(default_factory=dict)
    result: int | None = None


class Replay(linux.Process):
    """Run through main, including the scoped thread and calls into the library."""

    def __init__(self, image):
        super().__init__(image, SEED)
        self.names = {image.symbols[f"app::{name}"]: name for name in ("upper", "exchange", "snapshot")}
        self.calls, self.active, self.output = [], {}, bytearray()
        self.steps = 0
        self.shared_stores = set()

    def before(self, word):
        super().before(word)
        self.steps += 1
        need(self.steps < 2_000_000, "instruction limit")
        thread = self.current.number
        if thread in self.active and self.pc == self.active[thread].back:
            self.active.pop(thread).result = self.x[9]
        if self.pc in self.names:
            need(thread not in self.active, "unexpected nested call")
            call = Call(thread, self.names[self.pc], tuple(self.x[:4]), self.x[30])
            self.active[thread] = call
            self.calls.append(call)
        if thread in self.active:
            call = self.active[thread]
            # Both outcomes of the branch must lead to the same CAS, with the original operands.
            if word == 0xB4000030 or ordering.ordered(word) == "casal.w":
                call.operands[len(call.steps)] = (self.x[16], self.x[2])
            call.steps.append(self.pc)

    def access(self, kind, address, size, value):
        call = self.active.get(self.current.number)
        if call:
            call.accesses.append((len(call.steps) - 1, kind, address, size, value))

    def load(self, address, size):
        value = self.word(address, size)
        self.access("R", address, size, value)
        return value

    def store(self, address, size, value):
        if self.started > 1:
            self.shared_stores.add((address, size))
        self.access("W", address, size, value % (1 << (8 * size)))
        self.put(address, size, value)

    def system_call(self):
        if self.x[8] == 64 and self.x[0] == 1:  # write to stdout
            data, at = self.find(self.x[1], self.x[2])
            self.output.extend(data[at:at + self.x[2]])
            self.x[0] = self.x[2]
        else:
            super().system_call()


def inspect(machine):
    """Project the five call paths onto the three objects passed by the owner."""
    calls = machine.calls
    owner = [c for c in calls if c.thread == 1]
    other = [c for c in calls if c.thread == 2]
    need(machine.started == 2 and [c.name for c in other] == ["upper"]
         and [c.name for c in owner] == ["exchange", "snapshot"] * 2, "wrong call paths")
    source, flag, _, copy = owner[0].args
    cells = [(source, 8), (flag, 4), (copy, 8)]
    occupied = {i for a, n in cells for i in range(a, a + n)}
    need(all(a % n == 0 for a, n in cells) and len(occupied) == sum(n for _, n in cells),
         "unaligned or aliased objects")
    need(other[0].args[0] == source, "the readers have different sources")
    need(all(a + n <= source or source + 8 <= a for a, n in machine.shared_stores),
         "store overlaps the shared source after thread creation")
    sites = {}

    def path(call, expected):
        events = [(i, (kind, a, n, v)) for i, kind, a, n, v in call.accesses
                  if any(a < base + size and base < a + n for base, size in cells)]
        got = [e for _, e in events]
        need(got == expected, f"{call.name}: unexpected accesses {got}")
        return [i for i, _ in events]

    def site(call, index, label, opcode):
        pc = call.steps[index]
        word = machine.word(pc, 4)
        need(word == opcode, f"{label} at {pc:#x}: expected {opcode:08x}, saw {word:08x}")
        need(sites.setdefault(label, pc) == pc, f"{label} changed site")
        return pc

    upper = other[0]
    narrow, = path(upper, [("R", source + 4, 4, WIDE >> 32)])
    site(upper, narrow, "ldr w9,[x1]", 0xB9400029)
    need(upper.result == WIDE >> 32, "wrong upper half")

    for attempt, (exchange, snapshot) in enumerate((owner[:2], owner[2:])):
        expected, after = (5, 9) if attempt else (0, 5)
        need(exchange.args == (source, flag, expected, copy) and snapshot.args[0] == flag,
             "wrong arguments")
        writes = [("W", flag, 4, 9)] if attempt else []
        indices = path(exchange, [("R", source, 8, WIDE), ("R", flag, 4, 5), *writes, ("W", copy, 8, WIDE)])
        site(exchange, indices[0], "ldr x9,[x1]", 0xF9400029)
        cas = indices[1]
        if attempt:
            need(indices[2] == cas, "CAS read and write came from different instructions")
        # Six instructions in compare_swap_is_casal (virtual/specs/Ordered.antt).
        sequence = (("mov w16,w9", 0x2A0903F0), ("cbz x16,+4", 0xB4000030),
                    ("casal w16,w2,[x0]", 0x88F0FC02), ("mov w17,w9", 0x2A0903F1),
                    ("cmp x16,x17", 0xEB11021F), ("mov x9,x16", 0xAA1003E9))
        need(2 <= cas and cas + 3 < len(exchange.steps), "short compare sequence")
        pcs = [site(exchange, cas - 2 + i, *s) for i, s in enumerate(sequence)]
        need(pcs == list(range(pcs[0], pcs[0] + 24, 4)) and
             ordering.target(machine.word(pcs[1], 4), pcs[1]) == pcs[2], "broken compare sequence")
        need(all(exchange.operands[i] == (expected, 9) for i in (cas - 1, cas)), "wrong CAS operands")
        site(exchange, indices[-1], "str x9,[x0]", 0xF9000009)
        need(exchange.result == (105 if attempt else 5), "wrong compare result")
        load, = path(snapshot, [("R", flag, 4, after)])
        need(load > 0, "missing barrier")
        barrier = site(snapshot, load - 1, "dmb ish", ordering.BARRIER)
        need(site(snapshot, load, "ldar w9,[x0]", 0x88DFFC09) == barrier + 4, "barrier must precede ldar")
        need(snapshot.result == after, "wrong snapshot")
    return sites


def linked_replay(kit, elf, program, report=False):
    """The ELF supplies symbols and system calls. Match each tracked step to the linked file."""
    common.run(kit / "bin/rattle-native", "--image", elf, "-o", program, "--checked")
    data, binary = elf.read_bytes(), program.read_bytes()
    count, patches, segments = holds.check(data, binary, native=True)
    if report:
        print("image SHA256", holds.digest(data))
        print("Mach-O SHA256", holds.digest(binary))
        print(f"{count} code words checked, {patches} system calls redirected")

    image = linux.Image(elf)
    machine = Replay(image)
    machine.begin(image.entry, image.function("main"))
    machine.go(machine.x[30], 2_000_000)
    words = ordering.mac(program)
    slide = segments["__RTEXT"]["address"] - holds.image_of(data)[0][1]["address"]
    for call in machine.calls:
        for pc in call.steps:
            need(words.get(pc + slide) == machine.word(pc, 4), f"{call.name}: unbound word at {pc:#x}")
    return machine, slide, words


def check(kit, work):
    elf, program = work / "image.elf", work / "overlap"
    builder = holds.installed(kit)
    source = work / SOURCE.name
    source.write_bytes(SOURCE.read_bytes())
    builder.compile_project(kit / "bin/rattle-bootstrap", kit / "lib", source, work, elf, linux=True)
    print(common.host(), "baseline", (kit / "SOURCE").read_text().strip())
    print("source SHA256", holds.digest(source.read_bytes()))
    machine, slide, words = linked_replay(kit, elf, program, report=True)
    sites = inspect(machine)
    need(machine.output == EXPECTED.encode(), f"emulator output {machine.output!r}")
    observed = common.run(program, timeout=30)
    need(observed == EXPECTED, f"hardware output {observed!r}")
    print("hardware stdout\n" + observed, end="")
    print(f"emulator seed {SEED}, thread 2 reads source+4 (4 bytes), thread 1 reads source (8 bytes)")
    print("thread 1 compares 0, reads 5 without a write, then compares 5 and writes 9")
    for label, pc in sites.items():
        print(f"{pc + slide:#x} {words[pc + slide]:08x} {label}")

    # Re-link each altered image, but run it only in the emulator. The first three still print
    # the expected values. In particular a missing barrier must fail on the actual instruction.
    text = holds.image_of(elf.read_bytes())[0][1]
    controls = (("dmb ish", ordering.NOP, "dmb ish"),
                ("cbz x16,+4", ordering.NOP, "cbz x16,+4"),
                ("casal w16,w2,[x0]", 0x88B0FC02, "casal"),
                ("ldr w9,[x1]", 0xB9000029, "store overlaps"))
    for i, (label, replacement, reason) in enumerate(controls):
        altered = work / f"changed-{i}.elf"
        data = bytearray(elf.read_bytes())
        at = sites[label] - text["address"] + text["offset"]
        data[at:at + 4] = replacement.to_bytes(4, "little")
        altered.write_bytes(data)
        changed, moved, linked = linked_replay(kit, altered, work / f"changed-{i}")
        where = sites[label] + moved
        need(linked[where] == replacement, "control absent from the linked file")
        if label != "ldr w9,[x1]":
            need(changed.output == machine.output, "control unexpectedly changed output")
        try:
            inspect(changed)
        except common.Failed as failure:
            need(str(failure).startswith(reason), f"wrong refusal: {failure}")
            value = "same output" if changed.output == machine.output else "different output"
            print(f"refused {label} at {where:#x} replaced by {replacement:08x}, {value}")
        else:
            raise common.Failed(f"altered {label} accepted")
    print("PASS overlap (finite observation, no executable proof)")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--kit", help="installed Mac kit prefix")
    args = parser.parse_args()
    try:
        prefix = common.kit(args.kit).resolve()
        if (prefix / "libexec/bin/rattle-bootstrap").is_file():
            prefix = prefix / "libexec"
        with common.scratch() as folder:
            check(prefix, folder)
    except (common.Failed, ValueError) as error:
        sys.exit(f"FAIL overlap: {error}")
