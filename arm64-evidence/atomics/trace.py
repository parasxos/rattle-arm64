#!/usr/bin/env python3
# SPDX-License-Identifier: Apache-2.0
"""Run each generated function in an emulator, and check how it orders memory.

    trace.py FORM PROGRAM.elf             FORM is a form of storage or `pairs`
    trace.py FORM PROGRAM.elf --altered   weaken the instructions one by one too

It needs the `unicorn` package. PROGRAM.elf is an AArch64 Linux executable
of matrix.py or pairs.py with its symbols. Nothing here depends on how the
emulator orders memory: it runs one thread, and says only which accesses the
instructions make, in program order. The order that Arm promises for them
comes from the instructions themselves, by the rules in `Order`.
"""

import argparse
from collections import Counter
import re
import struct
import sys
from typing import NamedTuple

import unicorn
from unicorn import arm64_const as R

import cells as C
import pairs as P

STACK, STACK_SIZE = 0x7000_0000_0000, 0x10_0000
DATA, DATA_SIZE = 0x6000_0000_0000, 0x1000
RETURN = 0x5000_0000_0000
ATOMIC, SECOND, GUARD = DATA + 0x100, DATA + 0x200, DATA + 0x800
XZR = 31
DMB = {0b1011: "dmb ish", 0b1111: "dmb sy", 0b1001: "dmb ishld", 0b1101: "dmb ld",
       0b1010: "dmb ishst", 0b1110: "dmb st"}


# ---- Instructions

class Ordered(NamedTuple):
    """An instruction that orders memory, or accesses it in one indivisible step."""
    name: str
    size: int
    reads: bool
    writes: bool
    acquires: bool
    releases: bool
    base: int = XZR
    expected: int | None = None  # The register that a compare and swap compares with.
    value: int | None = None  # The register that a store or a swap writes.


def decode(word):
    """None for every instruction that is neither an ordered nor an atomic access, nor a barrier."""
    size, base, low = 1 << (word >> 30), word >> 5 & 31, word & 31
    if word & 0xFFFFF0FF == 0xD50330BF:
        return Ordered(DMB[word >> 8 & 15], 0, False, False, False, False)
    if word & 0x3F000000 == 0x08000000:
        kind = word >> 21 & 0b101  # o2 and o1
        first, last, middle = word >> 22 & 1, word >> 15 & 1, word >> 16 & 31
        if kind == 0b100 and last:
            if first:
                return Ordered("ldar", size, True, False, True, False, base)
            return Ordered("stlr", size, False, True, False, True, base, value=low)
        if kind == 0b101 and word >> 10 & 31 == 31:
            name = "cas" + "a" * first + "l" * last
            return Ordered(name, size, True, True, bool(first), bool(last), base, middle, low)
        raise ValueError(f"an exclusive access, {word:08x}")
    if word & 0x3F200C00 == 0x38200000:
        acquires, releases, source, which = word >> 23 & 1, word >> 22 & 1, word >> 16 & 31, word >> 12 & 15
        if which == 0b1100:
            return Ordered("ldapr", size, True, False, True, False, base)
        name = {0: "ldadd", 1: "ldclr", 2: "ldeor", 3: "ldset", 4: "ldsmax", 5: "ldsmin", 6: "ldumax",
                7: "ldumin", 8: "swp"}[which]
        # A load into the zero register does not acquire.
        return Ordered(name + "a" * acquires + "l" * releases, size, True, True,
                       bool(acquires) and low != XZR, bool(releases), base, value=source)
    return None


NOP = 0xD503201F


def weaker(word):
    """The same instruction without its acquire, and without its release."""
    if word & 0xFFFFF0FF == 0xD50330BF:
        return [("no barrier", NOP)]
    if word & 0x3F000000 == 0x08000000:
        if word >> 21 & 0b101 == 0b101:
            return [("no acquire", word & ~(1 << 22)), ("no release", word & ~(1 << 15))]
        # ldr and str with an offset of 0
        plain = word & 0xC0000000 | 0x39000000 | word & 0x00400000 | word & 0x3FF
        return [("no acquire" if word >> 22 & 1 else "no release", plain)]
    return [("no acquire", word & ~(1 << 23)), ("no release", word & ~(1 << 22))]


def narrower(word):
    """The same access to half as many bytes, if there is one."""
    return word - (1 << 30) if word >> 30 else None


# ---- What Arm keeps in order

class Event(NamedTuple):
    at: int  # The address of the instruction.
    name: str
    kind: str  # "R", "W" or a barrier, "F"
    address: int = 0
    size: int = 0
    acquires: bool = False
    releases: bool = False
    is_swap: bool = False  # The write of an instruction that acquires and releases.
    value: int = 0

    def meets(self, address, size):
        return self.kind != "F" and self.address < address + size and address < self.address + self.size


def is_directly(a, b, is_same):
    """One step of Arm's `ob` between two effects of a thread, `a` first in program order.

    These are the rules of `Directly` in proofs/apart/specs/Suffices.antt that need no dependency and no other
    thread, and the barriers for loads and for stores alone. Leaving rules out can only refuse correct code.
    """
    if "F" in (a.kind, b.kind):
        fence, other = (a, b) if a.kind == "F" else (b, a)
        if fence.name.endswith("ld"):
            return other is b or other.kind == "R"
        if fence.name.endswith("st"):
            return other.kind == "W"
        return True
    return (a.kind == "R" and a.acquires or b.kind == "W" and b.releases
            or a.kind == "W" and a.releases and b.kind == "R" and b.acquires and b.name != "ldapr"
            or a.is_swap or is_same)


class Order:
    def __init__(self, events, numbers):
        self.events = events
        count = len(events)
        self.after = [0] * count
        for i in reversed(range(count)):
            for j in range(i + 1, count):
                if is_directly(events[i], events[j], numbers[i] == numbers[j]):
                    self.after[i] |= 1 << j | self.after[j]

    def keeps(self, i, j):
        return bool(self.after[i] >> j & 1)


# ---- The machine

class Image:
    def __init__(self, path):
        self.bytes = data = open(path, "rb").read()
        if data[:4] != b"\x7fELF" or data[18:20] != b"\xb7\0":
            raise ValueError("not an ELF file for AArch64")
        header = struct.unpack_from("<HHIQQQIHHHHHH", data, 16)
        self.segments = []
        for i in range(header[9]):
            kind, flags, offset, address, _, stored, size, _ = struct.unpack_from("<IIQQQQQQ", data, header[4] + i * header[8])
            if kind == 1:
                self.segments.append((address, size, data[offset:offset + stored], flags))
        self.symbols = {}
        sections = [struct.unpack_from("<IIQQQQIIQQ", data, header[5] + i * header[10]) for i in range(header[11])]
        for _, kind, _, _, offset, size, link, _, _, _ in sections:
            if kind != 2:
                continue
            names = sections[link][4]
            for at in range(offset, offset + size, 24):
                name, _, _, section, value, _ = struct.unpack_from("<IBBHQQ", data, at)
                if section:
                    end = data.index(b"\0", names + name)
                    self.symbols[data[names + name:end].decode()] = value

        self.functions = {}
        for symbol, value in self.symbols.items():
            # Rattle's names are paths. Rust's end with the length of the last part and then that part.
            name = symbol.rsplit("::", 1)[-1]
            if symbol.startswith("_R"):
                name = next((part[2] for part in re.finditer(r"(?=(\d+)([a-z]\w*)$)", symbol)
                             if int(part[1]) == len(part[2])), "")
            self.functions.setdefault(name, set()).add(value)

    def function(self, name):
        found = self.functions.get(name, ())
        if len(found) != 1:
            raise ValueError(f"{len(found)} functions called {name}")
        return next(iter(found))


X = [getattr(R, f"UC_ARM64_REG_X{i}") for i in range(31)]


class Machine:
    def __init__(self, image, is_c, is_traced):
        self.is_c = is_c
        self.uc = uc = unicorn.Uc(unicorn.UC_ARCH_ARM64, unicorn.UC_MODE_ARM)
        uc.ctl_set_cpu_model(R.UC_CPU_ARM64_MAX)
        pages = set()
        for address, size, data, _ in image.segments:
            for page in range(address & ~0xFFF, address + size, 0x1000):
                pages.add(page)
        start = previous = None
        for page in [*sorted(pages), None]:
            if previous is not None and page != previous + 0x1000:
                uc.mem_map(start, previous + 0x1000 - start)
                start = None
            start = page if start is None else start
            previous = page
        for address, _, data, _ in image.segments:
            uc.mem_write(address, data)
        uc.mem_map(STACK, STACK_SIZE)
        uc.mem_map(DATA, DATA_SIZE)
        uc.mem_map(RETURN, 0x1000)
        self.events, self.numbers, self.count, self.now = [], [], 0, None
        if is_traced:
            uc.hook_add(unicorn.UC_HOOK_CODE, self.step)
            uc.hook_add(unicorn.UC_HOOK_MEM_READ | unicorn.UC_HOOK_MEM_WRITE, self.access)

    def word(self, address, size):
        return int.from_bytes(self.uc.mem_read(address, size), "little")

    def put(self, address, size, value):
        self.uc.mem_write(address, (value & (2 ** (8 * size) - 1)).to_bytes(size, "little"))

    def register(self, n):
        return 0 if n == XZR else self.uc.reg_read(X[n])

    def push(self, event):
        self.events.append(event)
        self.numbers.append(self.count)

    def step(self, uc, address, size, _):
        """Records what an ordered instruction is about to do."""
        self.count += 1
        self.at = address
        self.now = it = decode(self.word(address, 4))
        if it is None:
            return
        if not it.size:
            self.push(Event(address, it.name, "F"))
            return
        base = uc.reg_read(R.UC_ARM64_REG_SP) if it.base == XZR else self.register(it.base)
        mask = 2 ** (8 * it.size) - 1
        writes = it.writes
        if it.expected is not None:
            writes = self.word(base, it.size) == self.register(it.expected) & mask
        if it.reads:
            self.push(Event(address, it.name, "R", base, it.size, it.acquires, False))
        if writes:
            self.push(Event(address, it.name, "W", base, it.size, False, it.releases,
                            it.reads and it.acquires and it.releases, self.register(it.value) & mask))

    def access(self, uc, kind, address, size, value, _):
        if self.now is None:
            is_write = kind == unicorn.UC_MEM_WRITE
            self.push(Event(self.at, "str" if is_write else "ldr", "W" if is_write else "R", address, size,
                            value=value & (2 ** (8 * size) - 1) if is_write else 0))

    def call(self, function, arguments):
        uc = self.uc
        self.events, self.numbers, self.count, self.now = [], [], 0, None
        for i in range(31):
            uc.reg_write(X[i], 0xDEAD_0000 + i)
        for i, value in enumerate(arguments):
            uc.reg_write(X[i], value & C.MASK)
        # Rattle keeps the stack's limit in x27, and the distance to the thread's variables in x28.
        uc.reg_write(X[27], STACK + 0x2000)
        uc.reg_write(X[30], RETURN)
        uc.reg_write(R.UC_ARM64_REG_SP, STACK + STACK_SIZE - 0x1000)
        uc.emu_start(function, RETURN)
        if uc.reg_read(R.UC_ARM64_REG_PC) != RETURN:
            raise ValueError("the function did not return")
        return uc.reg_read(X[0 if self.is_c else 9])


# ---- One operation

class Wrong(Exception):
    """`kind` is which check failed."""

    def __init__(self, kind, text):
        super().__init__(f"{kind}: {text}")
        self.kind = kind


def require(condition, kind, text):
    if not condition:
        raise Wrong(kind, text)


class Matrix:
    """The cells of one form of storage."""

    def __init__(self, form, machines, image):
        self.form, self.machines, self.image = form, machines, image
        self.static = {}

    def items(self):
        return C.cells(self.form)

    def inputs(self, cell):
        return C.inputs(cell.type)

    def paths(self, cell):
        """Inputs that take each way through the function."""
        found = {}
        for start, a, b in C.inputs(cell.type):
            key = C.apply(cell.type, cell.operation, start, a, b)[2], start == a, start < a
            found.setdefault(key, (start, a, b))
        return list(found.values())

    def run(self, cell, given, is_traced):
        """Checks the values, and gives the address of the atomic, if it is known before the call."""
        machine, form, size = self.machines[is_traced], self.form, C.WIDTHS[cell.type] // 8
        start, a, b = given
        for i, value in enumerate((*C.GUARDS, 17)):
            machine.put(GUARD + 8 * i, 8, value)
        address = None
        own = [a % 2 ** (8 * size), b % 2 ** (8 * size), GUARD]
        neighbor = C.edges(cell.type)[1]
        if form == "pointer":
            address, first = ATOMIC, [ATOMIC]
        elif form == "slice":
            address, first = ATOMIC + size, [ATOMIC, 3, 1]
            for at in (ATOMIC, ATOMIC + 2 * size):
                machine.put(at, size, neighbor)
        elif form == "field":
            address, first = ATOMIC + size, [ATOMIC]
            for at in (ATOMIC, ATOMIC + 2 * size):
                machine.put(at, 1, 1)
        elif form == "static":
            address, first = self.static.get(cell.type), []
            if address is None:
                # Where the function's only indivisible access goes.
                self.machines[True].call(self.image.function(cell.name), own)
                used = {e.address for e in self.machines[True].events if e.kind != "F" and e.name not in ("ldr", "str")}
                require(len(used) == 1, "place", f"{len(used)} words have ordered accesses")
                address = self.static[cell.type] = used.pop()
                require(any(at <= address < at + length and flags & 2 for at, length, _, flags in self.image.segments),
                        "place", "the static is not in a writable segment")
                return self.run(cell, given, is_traced)
        else:
            first = [start % 2 ** (8 * size)]
        if address is not None:
            machine.put(address, size, start)
        returned = machine.call(self.image.function(cell.name), first + own)
        last, result, _ = C.apply(cell.type, cell.operation, start, a, b)
        guards, wanted = C.finished(result)
        require(returned == wanted, "value", f"returned {returned}, not {wanted}")
        found = tuple(machine.word(GUARD + 8 * i, 8) for i in range(4))
        require(found == guards, "value", f"left {found} in the guards, not {guards}")
        ended = machine.word(GUARD + 32, 8) if address is None else C.word(C.wrap(cell.type, machine.word(address, size)))
        require(ended == C.word(last), "value", f"ended with {ended}, not {C.word(last)}")
        if form in ("slice", "field"):
            for at in (ATOMIC, ATOMIC + 2 * size):
                width = size if form == "slice" else 1
                require(machine.word(at, width) == (neighbor if form == "slice" else 1), "value", "a neighbor changed")
        return address

    def check(self, cell, given):
        """The order of one run. Gives the instructions of the operation."""
        address = self.run(cell, given, True)
        if self.form == "private":
            return []
        events, numbers = self.machines[True].events, self.machines[True].numbers
        size = C.WIDTHS[cell.type] // 8
        first, last = 0, len(events)
        if self.form == "local":
            # From where the function shows the address to where it takes it back.
            for i, e in enumerate(events):
                if e.kind == "W" and e.size == 8 and e.name != "str" and STACK <= e.value < STACK + STACK_SIZE:
                    first, address, shown = i, e.value, e.address
                    break
            else:
                raise Wrong("place", "the function never shows its atomic")
            last = next(i for i, e in enumerate(events) if i > first and e.kind == "W" and e.address == shown)
        is_written = C.apply(cell.type, cell.operation, *given)[2]
        own = [i for i in range(first, last) if events[i].meets(address, size)]
        reads, writes = split(events, own)
        check_access(events, own, address, size)
        require(len(writes) == is_written, "steps", f"{len(writes)} writes")
        is_store = cell.operation == "store"
        require(reads or is_store, "steps", "no read")
        if is_written and not is_store:
            require(numbers[writes[0]] == numbers[reads[-1]], "steps", "it reads and writes in two steps")

        order = Order(events, numbers)
        guards = {}
        for i, e in enumerate(events):
            if GUARD <= e.address < GUARD + 32:
                require(e.address not in guards, "guards", "a guard is accessed twice")
                guards[e.address] = i
        require(len(guards) == 4, "guards", f"{len(guards)} of the guards are accessed")
        for k in range(4):
            guard = guards[GUARD + 8 * k]
            if k < 2 and is_written:
                require(guard < writes[0] and order.keeps(guard, writes[0]), "order",
                        f"plain access {k}, before the operation, can pass its write")
            if k >= 2 and not is_store:
                require(reads[-1] < guard and order.keeps(reads[-1], guard), "order",
                        f"plain access {k}, after the operation, can pass its read")
        return [events[i] for i in own]


def split(events, own):
    return [i for i in own if events[i].kind == "R"], [i for i in own if events[i].kind == "W"]


def check_access(events, own, address, size):
    for i in own:
        e = events[i]
        require((e.address, e.size) == (address, size), "width", f"{e.name} of {e.size} bytes at {e.address - address:+}")
        require(e.acquires if e.kind == "R" else e.releases, "mark", f"{e.name} is not ordered")


class Pairs:
    """Two operations on two words."""

    def __init__(self, machines, image):
        self.machines, self.image = machines, image

    def items(self):
        return P.PAIRS

    def inputs(self, pair):
        return P.inputs(pair.type)

    paths = inputs

    def run(self, pair, given, is_traced):
        machine, size = self.machines[is_traced], C.WIDTHS[pair.type] // 8
        x, y, a, b = given
        machine.put(ATOMIC, size, x)
        machine.put(SECOND, size, y)
        returned = machine.call(self.image.function(pair.name), [ATOMIC, SECOND, a, b])
        found = returned, machine.word(ATOMIC, size), machine.word(SECOND, size)
        require(found == P.results(pair, given), "value", f"{found}, not {P.results(pair, given)}")

    def check(self, pair, given):
        self.run(pair, given, True)
        events, size = self.machines[True].events, C.WIDTHS[pair.type] // 8
        order, sides = Order(events, self.machines[True].numbers), []
        for address in (ATOMIC, SECOND):
            own = [i for i, e in enumerate(events) if e.meets(address, size)]
            check_access(events, own, address, size)
            sides.append(own)
        for i in sides[0]:
            for j in sides[1]:
                one, two = events[i], events[j]
                # Acquire and release alone let a later read pass an earlier write.
                if pair.order == "ra" and one.kind == "W" and two.kind == "R":
                    continue
                require(i < j and order.keeps(i, j), "order", f"{two.name} ({two.kind}) can pass {one.name} ({one.kind})")
        return [e for e in events if e.kind == "F" or e.address in (ATOMIC, SECOND)]


# ---- Everything

def check_all(tests, out):
    failures, used, runs, traces = [], Counter(), 0, 0
    for item in tests.items():
        try:
            for given in tests.inputs(item):
                tests.run(item, given, False)
                runs += 1
            for given in tests.paths(item):
                names = {(e.at, e.name) for e in tests.check(item, given)}
                used.update(name for _, name in names)
                traces += 1
        except (Wrong, ValueError, unicorn.UcError) as error:
            failures.append(f"{item.name}: {error}")
    print(f"{len(tests.items())} functions, {runs} runs with the right values, {traces} traces in order, "
          f"{len(failures)} functions fail", file=out)
    print("  " + ", ".join(f"{count} {name}" for name, count in sorted(used.items())), file=out)
    for failure in failures[:20]:
        print("  FAIL " + failure, file=out)
    return not failures


def alter(tests, out):
    """Changes one instruction at a time and expects a refusal each time."""
    machine = tests.machines[True]
    told, missed = Counter(), []
    for item in tests.items():
        ways = tests.paths(item)
        sites = {}
        for given in ways:
            for e in tests.check(item, given):
                sites.setdefault(e.at, e)
        for at, e in sites.items():
            word = machine.word(at, 4)
            changes = weaker(word)
            if e.kind != "F" and narrower(word) is not None:
                changes.append(("half the width", narrower(word)))
            for name, changed in changes:
                machine.put(at, 4, changed)
                machine.uc.ctl_remove_cache(at, at + 4)
                kinds = set()
                for given in ways:
                    try:
                        tests.check(item, given)
                    except Wrong as wrong:
                        kinds.add(wrong.kind)
                    except (ValueError, unicorn.UcError):
                        kinds.add("crash")
                machine.put(at, 4, word)
                machine.uc.ctl_remove_cache(at, at + 4)
                if kinds:
                    told[name, "+".join(sorted(kinds))] += 1
                else:
                    missed.append(f"{item.name}: {e.name} with {name}")
    print(f"  altered: {sum(told.values())} refused, {len(missed)} not", file=out)
    for (name, kind), count in sorted(told.items()):
        print(f"    {name}: {count} by {kind}", file=out)
    for miss in missed[:20]:
        print("    MISSED " + miss, file=out)
    return not missed


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("form", choices=(*C.FORMS, "pairs"))
    parser.add_argument("elf")
    parser.add_argument("--altered", action="store_true")
    parser.add_argument("--c", action="store_true", help="a program by rustc, with C's calling convention")
    options = parser.parse_args()
    image = Image(options.elf)
    machines = [Machine(image, options.c, is_traced) for is_traced in (False, True)]
    tests = Pairs(machines, image) if options.form == "pairs" else Matrix(options.form, machines, image)
    is_right = check_all(tests, sys.stdout)
    if options.altered and is_right:
        is_right = alter(tests, sys.stdout)
    return 0 if is_right else 1


if __name__ == "__main__":
    sys.exit(main())
