#!/usr/bin/env python3
# SPDX-License-Identifier: Apache-2.0
"""Run the functions of shared.py with their threads, in an emulator.

    threads.py shared.elf [--seed N] [--only NAME] [--jobs N]

The threads take turns of a random length, so they also stop between the
load and the exchange of a retry loop. For each function this checks the
result and every access to the atomic that its frame shares: each has the
right width, acquires if it reads and releases if it writes. The emulator
lets no thread see another's stores late, so that part rests on the marks.
"""

import argparse
from collections import Counter, defaultdict
from multiprocessing import Pool
import random
import re
import sys

import a64
import cells as C
import shared
from trace import Image, decode

RETURN = 0x5000_0000_0000
STACK, STACK_SIZE = 0x7000_0000_0000, 16 << 20
MAPS = 0x6000_0000_0000
YIELD = 0xD503203F
ENOSYS, EAGAIN, EINVAL, ENOMEM = 38, 11, 22, 12
# AT_PAGESZ, and AT_HWCAP with the atomics of ARMv8.1
AUXILIARY = [6, 4096, 16, 1 << 8]
MARKS = {}


class Thread:
    def __init__(self, number, x, v, sp, pc, nzcv):
        self.number, self.x, self.v, self.sp, self.pc, self.nzcv = number, x, v, sp, pc, nzcv
        self.waits_at = None
        self.clears = 0


class Process(a64.Machine):
    """Enough of Linux for a program that starts threads, waits for them and prints."""

    def __init__(self, image, seed):
        super().__init__()
        self.random = random.Random(seed)
        for address, size, data, _ in image.segments:
            self.regions.append((address, address + size, bytearray(data.ljust(size, b"\0"))))
        self.regions.insert(0, (STACK, STACK + STACK_SIZE, bytearray(STACK_SIZE)))
        self.maps = MAPS
        self.threads, self.current, self.started = [], None, 1
        self.is_called = self.is_watched = False
        self.now = None
        self.marked, self.plain, self.last, self.steps = Counter(), {}, {}, 0
        self.turn_ends = False
        self.returns = None

    def find(self, address, size):
        regions = self.regions
        for i, (start, end, data) in enumerate(regions):
            if start <= address and address + size <= end:
                if i > 3:
                    regions.insert(0, regions.pop(i))
                return data, address - start
        raise a64.Stop(f"no memory at {address:#x}, at the instruction {self.pc:#x}")

    # ---- What the accesses are

    def before(self, word):
        if word in MARKS:
            self.now = MARKS[word]
        else:
            self.now = MARKS[word] = decode(word)
        if word == YIELD:
            self.turn_ends = True

    def note(self, kind, address, size):
        it, thread = self.now, self.current.number
        self.steps += 1
        if it is None:
            self.plain.setdefault((address, size, kind, thread), self.steps)
        else:
            is_marked = it.acquires if kind == "R" else it.releases
            self.marked[address, size, kind, is_marked, thread, it.name] += 1
            self.last[address, thread] = self.steps

    def load(self, address, size):
        if self.is_watched:
            self.note("R", address, size)
        return self.word(address, size)

    def store(self, address, size, value):
        if self.is_watched:
            self.note("W", address, size)
        self.put(address, size, value)

    # ---- Linux

    def system_call(self):
        number, (a, b, c, d, e) = self.x[8], self.x[:5]
        result = 0
        if number == 222:  # mmap
            size = b + 4095 & ~4095
            if d & 0x10 and any(start <= a and a + size <= end for start, end, _ in self.regions):
                result = a
            elif size > 1 << 32:
                result = -ENOMEM
            else:
                result, self.maps = self.maps, self.maps + size + (1 << 20)
                self.regions.append((result, result + size, bytearray(size)))
        elif number == 215:  # munmap
            self.regions = [it for it in self.regions if not (a <= it[0] and it[1] <= a + b)]
        elif number == 220:  # clone
            self.started += 1
            # What the owner did before it had a thread to share with needs no order.
            self.is_watched = self.is_called
            result = 1000 + self.started
            child = Thread(self.started, list(self.x), list(self.v), b, self.pc + 4, self.nzcv)
            child.x[0] = 0
            child.clears = e if a & 0x200000 else 0
            if a & 0x100000:
                self.put(c, 4, result)
            self.threads.append(child)
        elif number == 98:  # futex
            operation = b & 0x7F
            if operation in (0, 9):
                if self.word(a, 4) != c & 0xFFFFFFFF:
                    result = -EAGAIN
                else:
                    self.current.waits_at, self.turn_ends = a, True
            elif operation in (1, 10):
                result = self.wake(a, c & 0xFFFFFFFF)
            else:
                result = -ENOSYS
        elif number == 93:  # exit
            thread = self.current
            self.threads.remove(thread)
            if thread.clears:
                self.put(thread.clears, 4, 0)
                self.wake(thread.clears, 1)
            self.turn_ends = True
        elif number == 94:  # exit_group
            raise a64.Stop(f"the program exits with {a}")
        elif number == 163:  # getrlimit
            self.put(b, 8, 1 << 20)
            self.put(b + 8, 8, 1 << 20)
        elif number == 179:  # sysinfo
            for at in range(0, 112, 8):
                self.put(a + at, 8, 0)
            self.put(a + 32, 8, 1 << 30)
            self.put(a + 104, 4, 1)
        elif number == 135:  # rt_sigprocmask, which the start uses to touch the stack
            result = -EINVAL if a > 2 else 0
        elif number in (134, 226, 233, 124, 96, 99, 132):  # signals, mprotect, madvise, yield and the like
            self.turn_ends = number == 124
        else:
            raise a64.Unknown(f"the system call {number}")
        self.x[0] = result & a64.ONES

    def wake(self, address, count):
        woken = 0
        for thread in self.threads:
            if thread.waits_at == address and woken < count:
                thread.waits_at = None
                woken += 1
        return woken

    # ---- Turns

    def enter(self, thread):
        self.current = thread
        self.x, self.v, self.sp, self.pc, self.nzcv = thread.x, thread.v, thread.sp, thread.pc, thread.nzcv

    def leave(self, thread):
        thread.sp, thread.pc, thread.nzcv = self.sp, self.pc, self.nzcv

    def go(self, end, limit):
        """Until the first thread is at `end`."""
        first, done = self.threads[0], 0
        while done < limit:
            ready = [it for it in self.threads if it.waits_at is None]
            if not ready:
                raise a64.Stop("every thread waits")
            thread = self.random.choice(ready)
            self.enter(thread)
            self.turn_ends = False
            turn = 1 << 30 if len(ready) == 1 else self.random.randrange(1, 200)
            for _ in range(turn):
                pc = self.pc
                if pc == end and thread is first:
                    self.leave(thread)
                    return
                word = self.word(pc, 4)
                done += 1
                if word & 0xFFE0001F == 0xD4000001:
                    self.system_call()
                    self.pc = pc + 4
                else:
                    self.before(word)
                    a64.decoded(word)(self)
                    self.pc = pc + 4 if self.pc == pc else pc if self.pc is None else self.pc
                if self.turn_ends or len(ready) != 1 and done >= limit:
                    break
                # A lone thread may have started or woken another.
                if turn == 1 << 30 and len(self.threads) > 1 and not done & 63:
                    break
            self.leave(thread)
        raise a64.Stop(f"it does not end in {limit} instructions")

    def begin(self, entry, main):
        """From where Linux starts the program to where its `main` starts."""
        top = STACK + STACK_SIZE - 0x4000
        name = top + 0x200
        self.put(name, 8, int.from_bytes(b"program\0", "little"))
        # One argument, no variables, and the auxiliary vector.
        for i, value in enumerate((1, name, 0, 0, *AUXILIARY, 0, 0)):
            self.put(top + 8 * i, 8, value)
        self.threads = [Thread(1, [0] * 32, [0] * 32, top, entry, 0)]
        self.go(main, 5_000_000)

    def call(self, function, limit):
        first = self.threads[0]
        saved = list(first.x), list(first.v), first.sp, first.pc
        first.sp -= 0x100
        first.x[30], first.pc = RETURN, function
        self.is_called, self.marked, self.plain, self.last = True, Counter(), {}, {}
        self.go(RETURN, limit)
        self.is_called = self.is_watched = False
        result = first.x[9]
        first.x[:], first.v[:], first.sp, first.pc = saved
        return result


def shared_type(name):
    return name.removeprefix("handoff_") if name.startswith("handoff_") else name.split("_")[0]


def check(process, image, name, wanted):
    """Gives the instructions that accessed the shared atomic, and how many threads did."""
    result = process.call(image.function(name), 60_000_000)
    if result != wanted:
        raise ValueError(f"returned {result}, not {wanted}")
    size = C.WIDTHS[shared_type(name)] // 8
    uses = defaultdict(Counter)
    for (address, _, _, _, thread, _), count in process.marked.items():
        uses[address][thread] += count
    least = min(shared.ROUNDS, shared.HANDOFFS)
    threads = 2 if name.startswith("handoff_") else shared.HELPERS + 1
    own = [address for address, by in uses.items()
           if STACK <= address < STACK + STACK_SIZE and len([n for n in by.values() if n >= least]) == threads]
    if len(own) != 1:
        raise ValueError(f"{len(own)} atomics in the frame that {threads} threads use")
    at = own[0]
    # The owner may use it plainly again once the other threads are through with it.
    shared_until = max(step for (address, thread), step in process.last.items() if address == at and thread != 1)
    for (address, width, kind, thread), step in process.plain.items():
        if address < at + size and at < address + width and (thread != 1 or step < shared_until):
            raise ValueError(f"a plain access ({kind}) of {width} bytes by thread {thread}")
    names = Counter()
    for (address, width, kind, is_marked, thread, instruction), count in process.marked.items():
        if address < at + size and at < address + width:
            if (address, width) != (at, size) or not is_marked:
                raise ValueError(f"{instruction} ({kind}) of {width} bytes is not ordered or not whole")
            names[instruction] += count
    return names


def work(given):
    path, seed, rows = given
    image = Image(path)
    process = Process(image, seed)
    out = []
    try:
        process.begin(image.entry, image.function("main"))
    except (a64.Stop, ValueError) as error:
        return [("the start", f"{error} (in {where(image, process.pc)})", None)]
    for name, wanted in rows:
        try:
            out.append((name, None, check(process, image, name, wanted)))
        except (a64.Stop, ValueError) as error:
            out.append((name, f"{error} (in {where(image, process.pc)})", None))
            if isinstance(error, a64.Stop):
                process = Process(image, seed)
                process.begin(image.entry, image.function("main"))
    return out


def where(image, pc):
    """The function that has an address, for a message."""
    below = [(value, name) for name, value in image.symbols.items() if pc is not None and value <= pc]
    if not below:
        return "no function"
    value, name = max(below)
    return f"{name}+{pc - value:#x}"


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("elf")
    parser.add_argument("--seed", type=int, default=1)
    parser.add_argument("--only", default="")
    parser.add_argument("--jobs", type=int, default=2)
    options = parser.parse_args()
    lines = [line.split() for line in shared.program()[1].splitlines()]
    rows = [(name, int(value)) for name, value in lines if re.search(options.only, name)]
    parts = [(options.elf, options.seed, rows[i::4 * options.jobs]) for i in range(4 * options.jobs)]
    with Pool(options.jobs) as pool:
        found = [row for part in pool.imap_unordered(work, [it for it in parts if it[2]]) for row in part]
    failures = [f"{name}: {error}" for name, error, _ in found if error]
    names = sum((it for _, _, it in found if it), Counter())
    print(f"{len(found)} functions with threads, {len(failures)} fail")
    print("  accesses to the shared atomics: " + ", ".join(f"{n} {name}" for name, n in sorted(names.items())))
    for failure in failures[:20]:
        print("  FAIL " + failure)
    return 1 if failures else 0


if __name__ == "__main__":
    sys.exit(main())
