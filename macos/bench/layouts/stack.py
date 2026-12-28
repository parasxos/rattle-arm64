# SPDX-License-Identifier: Apache-2.0
"""Run a static ARM64 Linux program in Unicorn, and see how much stack it uses between two reads of the clock.

`arm64-evidence/sensitivity/machine.py` answers the system calls. No program here reaches a real one."""

from pathlib import Path
import struct
import sys

from unicorn import UC_ARCH_ARM64, UC_HOOK_INTR, UC_MODE_ARM, Uc, UcError
from unicorn import arm64_const as A

sys.path.insert(0, str(Path(__file__).resolve().parents[3] / "arm64-evidence/sensitivity"))
import machine  # noqa: E402

PAGE = 0x1000
SUPERVISOR_CALL = 2
CLOCK_GETTIME, MUNMAP, MREMAP, MMAP = 113, 215, 216, 222
# What the stack is filled with, and how far down. A phase that wrote all of it would be an error.
PAINT, PAINTED = b"\xa5", 32 << 20


class Painted(machine.State):
    """At each read of the clock, finds the lowest byte of the stack that has changed since the last one."""

    def __init__(self, uc, case):
        super().__init__(uc, case)
        self.depths, self.base = [], None

    def interrupt(self, uc, number, _):
        if number != SUPERVISOR_CALL:
            return self.stop(f"exception {number}")
        x = [uc.reg_read(it) for it in machine.X[:9]]
        try:
            result = self.answered(x[8], x)
        except UcError:
            result = -14
        self.calls.append((x[8], *x[:6], result))
        uc.reg_write(A.UC_ARM64_REG_X0, result & 2**64 - 1)

    def answered(self, number, x):
        if number == CLOCK_GETTIME:
            self.mark()
        if number == MREMAP:
            at = self.call(MMAP, [0, x[2], 3, 0x22])
            if at > 0:
                self.uc.mem_write(at, bytes(self.uc.mem_read(x[0], min(x[1], x[2]))))
                self.call(MUNMAP, x)
            return at
        return self.call(number, x)

    def mark(self):
        if self.base is not None:
            below = bytes(self.uc.mem_read(self.base - PAINTED, PAINTED))
            self.depths.append(len(below.lstrip(PAINT)))
        self.base = self.uc.reg_read(A.UC_ARM64_REG_SP)
        self.uc.mem_write(self.base - PAINTED, PAINT * PAINTED)


def run(elf, arguments, given):
    """How the program ended, what it said, and the depth of each phase in bytes."""
    uc = Uc(UC_ARCH_ARM64, UC_MODE_ARM)
    uc.ctl_set_cpu_model(A.UC_CPU_ARM64_MAX)
    entry, table = struct.unpack_from("<QQ", elf, 24)
    size, count = struct.unpack_from("<HH", elf, 54)
    for i in range(count):
        kind, _, offset, address, _, held, span, _ = struct.unpack_from("<IIQQQQQQ", elf, table + size * i)
        if kind == 1:
            uc.mem_map(address, (span + PAGE - 1) & -PAGE)
            uc.mem_write(address, elf[offset:offset + held])
    uc.mem_map(machine.STACK, machine.STACK_SIZE)

    state = Painted(uc, machine.Case(tuple(arguments), given))
    at = machine.STACK + machine.STACK_SIZE - PAGE
    pointers = []
    for word in ("program", *arguments):
        uc.mem_write(at, word.encode() + b"\0")
        pointers.append(at)
        at += len(word) + 1
    # The arguments, then an empty environment and an empty list of what the system tells a program.
    start = struct.pack(f"<{len(pointers) + 6}Q", len(pointers), *pointers, 0, 0, 0, 0, 0)
    sp = machine.STACK + machine.STACK_SIZE - 2 * PAGE
    uc.mem_write(sp, start)
    uc.reg_write(A.UC_ARM64_REG_SP, sp)
    uc.hook_add(UC_HOOK_INTR, state.interrupt)
    try:
        uc.emu_start(entry, 0)
        end = state.end or "no end"
    except UcError as error:
        end = state.end or f"{error} at {uc.reg_read(A.UC_ARM64_REG_PC):#x}"
    return end, state.written[1].decode(), state.depths
