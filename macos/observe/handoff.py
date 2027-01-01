#!/usr/bin/env python3
# SPDX-License-Identifier: Apache-2.0
"""Check one scoped thread's allocated job and completion in the installed Mac kit."""

import argparse
import os
from pathlib import Path
import re
import subprocess
import sys
from typing import NamedTuple

import barriers
import common
from common import need
import ordering
import overlap
from overlap import holds, linux
import paths
import schedules


def numbers(*values):
    return " ".join(f"(\\nat {x})" for x in values)


class Access(NamedTuple):
    thread: int
    step: int
    pc: int
    kind: str
    address: int
    width: int
    value: int

    def term(self, word):
        op = {"R": "read", "W": "write"}[self.kind]
        return f"({op} {numbers(self.thread, self.step, word(self.pc), self.address, self.width, self.value)})"


class Replay(overlap.Replay):
    """Keep the allocator's return addresses and all accesses to its mapped memory."""

    def __init__(self, image):
        super().__init__(image)
        self.symbols = image.symbols
        self.pending, self.allocated, self.freed = {}, {}, {}
        self.events, self.wakes, self.start = [], [], []
        self.clone = self.first = self.run = self.join = None

    def before(self, word):
        super().before(word)
        t = self.current.number
        if t == 2 and self.run is None:
            self.start.append(self.pc)
        if t == 2 and self.first is None:
            self.first = self.steps, self.pc, self.sp, self.x[0], self.x[4], self.x[5]
        if self.pc == self.symbols["global::extern-allocate"]:
            need(t not in self.pending, "nested allocation")
            self.pending[t] = self.x[30], self.x[0], self.x[1]
        if t in self.pending and self.pc == self.pending[t][0]:
            _, size, alignment = self.pending.pop(t)
            need(self.x[0] not in self.allocated, "unexpected address reuse")
            self.allocated[self.x[0]] = self.steps, t, size, alignment
        if self.pc == self.symbols["global::extern-deallocate"]:
            need(self.x[0] not in self.freed, "duplicate free")
            self.freed[self.x[0]] = self.steps, t, self.x[1], self.x[2]
        if self.pc == self.symbols["std::thread::scoped::run"]:
            need(self.run is None and t == 2, "wrong scoped child")
            self.run = self.steps, self.x[0]
        if self.pc == self.symbols["std::thread::wait_for"]:
            need(self.join is None and t == 1, "wrong joiner")
            self.join = self.steps, self.x[0], self.x[1]

    def access(self, kind, address, size, value):
        super().access(kind, address, size, value)
        if address < linux.STACK and linux.MAPS < address + size:
            self.events.append(Access(self.current.number, self.steps, self.pc, kind, address, size, value))

    def system_call(self):
        self.steps += 1  # Linux dispatches system calls without before().
        if self.x[8] == 220:
            need(self.clone is None and self.current.number == 1 and self.x[0] == 0x50F00,
                 "unexpected clone")
            self.clone = self.steps, self.pc, self.x[1], self.x[4], self.x[5]
        if self.x[8] == 98 and self.x[1] == 129 and self.current.number == 2:
            self.wakes.append((self.steps, self.x[0]))
        super().system_call()

    def lifetime(self, address, size, align, owner):
        start, t, n, a = self.allocated[address]
        end, u, m, b = self.freed[address]
        need((t, n, a, u, m, b) == (1, size, align, owner, size, align) and
             linux.MAPS <= address < address + size <= linux.STACK and
             address % align == 0 and start < end, "wrong allocation or deallocation")
        return start, [e for e in self.events if start < e.step < end
                       and e.address < address + size and address < e.address + e.width], end


def linked(kit, elf, program):
    common.run(kit / "bin/rattle-native", "--image", elf, "-o", program, "--checked")
    data, binary = elf.read_bytes(), program.read_bytes()
    _, _, segments = holds.check(data, binary, native=True)
    image = linux.Image(elf)
    machine = Replay(image)
    machine.begin(image.entry, image.function("main"))
    machine.go(machine.x[30], 2_000_000)
    overlap.inspect(machine)
    need(machine.output == overlap.EXPECTED.encode(), "unexpected replay output")
    delta = segments["__RTEXT"]["address"] - holds.image_of(data)[0][1]["address"]
    words = ordering.mac(program)

    def word(pc):
        need(words.get(pc + delta) == machine.word(pc, 4), f"unbound guest word at {pc:#x}")
        return words[pc + delta]

    return machine, word, delta, segments["__TEXT"]["address"]


def disjoint(job, done, result):
    blocks = [(job, 48), (done, 4), (result, 4)]
    need(len({i for a, n in blocks for i in range(a, a + n)}) == 56, "aliased allocations")


class Sample(NamedTuple):
    frame: int
    sp: int
    entry: int
    back: int
    target: int
    job: int
    source: int
    done: int
    result: int
    claim: int
    early: int
    count: int
    value: int
    initial: int

    @classmethod
    def parse(cls, row, base):
        (frame, flags, stack, job, entry, number, sp, back, page, source, done, result,
         claim, early, count, value, initial, target) = (int(x, 16) for x in row[3:])
        need((flags, stack, number, page) == (0x50F00, sp, 220, 4096), "wrong clone fields")
        return cls(frame, sp, entry + base, back + base, target + base, job, source,
                   done, result, claim, early, count, value, initial)


class Receipt(NamedTuple):
    returned: int
    callback: int
    adopter: int
    waker: int
    address: int
    width: int
    printed: int


class Native(NamedTuple):
    create: Sample
    adopt: Sample
    receipt: Receipt
    pc: int
    argument: int


def project(machine, word, barrier, sites, native):
    clone, site, sp, job, entry = machine.clone
    child, back, stack, zero, handed, code = machine.first
    run, argument = machine.run
    join, done, result = machine.join
    need((back, stack, zero, handed, code) == (site + 4, sp, 0, job, entry)
         and argument == job and machine.start[-1] == machine.symbols["std::thread::scoped::run"]
         and clone < child <= run < join and sp % 16 == 0, "bad thread start")
    for pc in machine.start:
        word(pc)
    disjoint(job, done, result)
    begin, events, end = machine.lifetime(job, 48, 8, 2)
    need(len(events) == 12, "extra or missing job access")
    terms, accesses = {}, []
    for i, (w, r) in enumerate(zip(events[:6], events[6:])):
        need(w.address == job + 8 * i and run < r.step, "job layout or read before run")
        name = f"Job.word{i}"
        copy = ("first", "second", "tail")[i // 2]
        args = numbers(begin, w.step, clone, child, r.step, end, w.address, w.value, word(w.pc), word(r.pc))
        accesses.extend((w, r))
        terms[name] = (f"Transfer {numbers(w.address, w.value, begin)} {w.term(word)} "
                       f"{numbers(clone, barrier, child)} {r.term(word)} {numbers(end)}",
                       f"transferred {args} {copy} " + "earlier " * 5)

    source = next(c.args[0] for c in machine.calls if c.name == "upper")
    need([e.value for e in events[:3]] == [source, done, result], "job differs from worker or join")
    f0, flag, f1 = machine.lifetime(done, 4, 4, 1)
    r0, data, r1 = machine.lifetime(result, 4, 4, 1)
    need(len(flag) == len(data) == 4, "extra or missing completion access")
    init, old, signal, acquire = flag
    w, w2, r, r2 = data
    need((init.thread, init.kind, init.address, init.width, init.value) == (1, "W", done, 4, 0)
         and f0 < init.step < begin and r0 < begin and end < w.step and r2.step < min(f1, r1)
         and join < acquire.step and w.value == overlap.WIDE >> 32 and w.address == result,
         "wrong completion lifetime or value")
    need(machine.wakes and machine.wakes[0][1] == done and signal.step < machine.wakes[0][0],
         "wrong completion wake")
    args = numbers(w.step, w2.step, signal.step, acquire.step, r.step, r2.step, result, done, w.value)
    publication = (w, w2, old, signal, acquire, r, r2)
    indices = numbers(result, done, w.value, w.step, signal.step, r2.step)
    terms["Job.join"] = (f"Joined {indices} " + " ".join(e.term(word) for e in publication),
                         f"joined {args} " + "earlier " * 5)

    # Infer the offsets from the native sample. The six replay lemmas and
    # the join must use those same offsets from their own heap/stack bases.
    mac = native.adopt
    offsets = (mac.job - mac.claim, mac.source - mac.count, mac.done - mac.claim, mac.result - mac.claim)
    need(min(offsets) >= 0, "unexpected layout of the scoped job")
    parent = next(c for c in machine.calls if c.name == "exchange")
    wide, = [v for _, kind, address, width, v in parent.accesses
             if (kind, address, width) == ("R", source, 8)]
    lifetime = (f"(lifetime {numbers(begin, clone, child, end, f0, f1, r0, r1)} "
                f"{init.term(word)} {numbers(*machine.wakes[0])})")
    claim = (f"Handoff (sites {numbers(*sites, argument, wide)}) {lifetime} "
             f"(boundary (sample {numbers(*native.create)}) (sample {numbers(*native.adopt)})) "
             f"(receipt {numbers(*native.receipt)}) {numbers(native.pc, native.argument)}")
    args = numbers(*sites, mac.frame, mac.sp, native.receipt.adopter, mac.value,
                   events[3].value, events[5].value, mac.claim, mac.count, *offsets,
                   begin, clone, child, end, w.step, signal.step, machine.wakes[0][0], r2.step,
                   f0, f1, r0, r1, init.step, word(init.pc))
    inputs = " ".join(e.term(word) for e in (*accesses, *publication))
    proofs = " ".join(f'"{name}"' for name in terms)
    terms["Job.handoff"] = (claim, f"connected {args} {inputs} {proofs} " + "earlier " * 7)
    return terms, signal.pc, acquire.pc


def kernel(kit, work, terms, control=None):
    proof = work / "observed.core.antt"
    text = Path(__file__).with_name("Handoff.core.antt").read_text()
    for name, (claim, witness) in terms.items():
        text += f'\n"{name}" : {claim}\n"{name}" = {witness.strip()}\n'
    proof.write_text(text)
    show = [x for name in terms for x in ("--show", name)]
    run = subprocess.run([kit / "bin/antt-core", "--kernel", "new", "--allow-native-ext", "nat",
                          *show, proof], text=True, capture_output=True, timeout=30)
    log = run.stdout + run.stderr
    if not control:
        need(run.returncode == 0 and run.stdout.splitlines()[-1:] == ["passed"]
             and log.count("axioms: none") == len(terms), log[-1000:])
        print("kernel accepted six transferred words, Job.join and Job.handoff without axioms")
    else:
        name, change = control
        reason = re.search(rf'"{re.escape(name)}": (?:[0-9]+:[0-9]+: )?(IndexMismatch|TypeMismatch):', log)
        need(run.returncode == 1 and reason and "passed" not in log.splitlines(), log[-1000:])
        print(f"kernel refused {name} ({reason[1]}) {change}")


def native(work, program, machine, delta, base):
    """Match the real pthread frame and the job at the two sides of the launch."""
    library = work / "handoff.dylib"
    common.run("xcrun", "clang", "-O1", "-arch", "arm64", "-Wall", "-Werror", "-dynamiclib",
               Path(__file__).with_suffix(".c"), "-o", library)
    run = subprocess.run([program], env={**os.environ, "DYLD_INSERT_LIBRARIES": str(library)},
                         text=True, capture_output=True, timeout=30)
    need(run.returncode == 0 and run.stdout == overlap.EXPECTED, "unexpected hardware result")
    lines = [line.split() for line in run.stderr.splitlines()]
    need([line[0] for line in lines] in (["create", "adopt", "wake"], ["create", "adopt", "wake", "wake"]),
         "missing native handoff or extra event")
    create, adopt = (Sample.parse(row, base) for row in lines[:2])
    frame, sp, entry, back, target, job = adopt[:6]
    need(sp and sp % 16 == 0 and frame and frame % 16 == 0 and adopt.claim and adopt.count
         and adopt.source and job and job % 8 == 0 and adopt.done and adopt.result
         and adopt.done % 4 == adopt.result % 4 == 0, "invalid frame or job address")
    disjoint(job, adopt.done, adopt.result)
    returned, after = [base + int(row[1], 16) for row in lines[:2]]
    callback, thread = base + int(lines[0][2], 16), int(lines[1][2], 16)
    wakes = [tuple(int(x, 16) for x in row[1:]) for row in lines[2:]]
    need(len(wakes[0]) == 3 and wakes[1:] in ([], [(thread, adopt.count, 4)]), "unexpected native wake")
    receipt = Receipt(returned, callback, thread, *wakes[0], int(run.stdout.split()[-1]))

    # The callback passed to pthread_create calls adopt, then rat_resume.
    places, text = barriers.words(program)
    resume, = [int(line.split()[0], 16) for line in common.run("nm", "-n", program).splitlines()
               if line.endswith(" T _rat_resume")]
    need(callback in text and after in text and resume in text
         and places[callback + 12] == 0xAA0003F3  # mov x19,x0
         and ordering.called(places[callback + 16], callback + 16) == after - 52  # 13 words through setspecific
         and paths.stubs(program).get(ordering.called(places[after - 4], after - 4)) == "_pthread_setspecific"
         and places[callback + 20] == 0xAA1303E0  # mov x0,x19
         and ordering.called(places[callback + 24], callback + 24) == resume, "wrong child callback")
    # Replay only the sampled registers in the linked rat_resume. Other slots
    # are zero placeholders and no claim is made about their contents.
    cpu = linux.a64.Machine()
    cpu.add_region(frame, bytearray(784))
    for offset, x in [(0, 0x50F00), (8, sp), (24, 4096), (32, job), (40, entry), (64, 220),
                      (144, sp), (152, back)]:
        cpu.put(frame + offset, 8, x)
    cpu.x[0] = frame
    for pc in range(resume, resume + 41 * 4, 4):
        cpu.pc = pc
        if places[pc] == 0xD51B4211:  # msr NZCV,x17
            cpu.nzcv = cpu.x[17] >> 28 & 15
        else:
            linux.a64.decoded(places[pc])(cpu)
        if cpu.pc != pc:
            break
    need(cpu.pc == back and cpu.sp == sp and cpu.x[0] == 0 and cpu.x[4] == job
         and cpu.x[5] == entry, "linked resume did not restore child")
    # Continue with the *sampled* relocated descriptor word, which is not
    # initialized in the file. Every PC must follow the linked replay path.
    cpu.add_region(entry - 8, bytearray(target.to_bytes(8, "little")))
    for pc in machine.start[:-1]:
        need(cpu.pc == pc + delta, "linked child diverged before scoped::run")
        linux.a64.decoded(places[cpu.pc])(cpu)
        if cpu.pc == pc + delta:
            cpu.pc += 4
    print(f"native pthread_create at {returned - 4:#x}, callback {callback:#x}")
    print(f"linked resume {resume:#x} through {back:#x} to scoped::run {cpu.pc:#x}")
    print("hardware stdout\n" + run.stdout, end="")
    return Native(create, adopt, receipt, cpu.pc, cpu.x[0])


def check(kit, work):
    elf, program = work / "image.elf", work / "overlap"
    source = work / overlap.SOURCE.name
    source.write_bytes(overlap.SOURCE.read_bytes())
    holds.installed(kit).compile_project(kit / "bin/rattle-bootstrap", kit / "lib", source, work, elf, linux=True)
    print(common.host(), "baseline", (kit / "SOURCE").read_text().strip())
    machine, word, delta, base = linked(kit, elf, program)
    for path in (source, elf, program):
        print(path.name, "SHA256", holds.digest(path.read_bytes()))
    need(schedules.masked(schedules.render(program)) == schedules.masked(schedules.DATA.read_text()),
         "runtime differs from RuntimeWords.antt")
    (call, fence), = [(pc, before) for pc, (name, before, _) in barriers.placed(program).items()
             if name == "_pthread_create"]
    places, _ = barriers.words(program)
    barrier = places[fence]
    # The runtime sets the pthread callback argument in X2 between the
    # barrier and the call. Compare it to what the probe actually received.
    launcher = linux.a64.Machine()
    for pc in range(fence + 4, call, 4):
        launcher.pc = pc
        linux.a64.decoded(places[pc])(launcher)
    print(f"runtime barrier {fence:#x} before pthread_create {call:#x}")
    observed = native(work, program, machine, delta, base)
    sites = (call, launcher.x[2], machine.clone[1] + delta, machine.clone[4] + delta, machine.start[-1] + delta)
    terms, release, acquire = project(machine, word, barrier, sites, observed)
    print(f"seed {overlap.SEED}, result published at {release + delta:#x}, acquired at {acquire + delta:#x}")
    kernel(kit, work, terms)

    # Both samples still agree. Only the result slot is moved by one u32,
    # leaving the launch, wake, replay accesses and hardware output intact.
    shifted = observed.adopt._replace(result=observed.adopt.result + 4)
    mismatch = observed._replace(create=shifted, adopt=shifted)
    moved, _, _ = project(machine, word, barrier, sites, mismatch)
    need(all(moved[k] == terms[k] for k in terms if k != "Job.handoff"),
         "pointer control changed the replay")
    kernel(kit, work, moved, ("Job.handoff", "with both native result pointers shifted"))

    # Re-link without the release bit. Never execute the altered file on hardware.
    changed = work / "unpublished.elf"
    text = holds.image_of(elf.read_bytes())[0][1]
    at = text["offset"] + release - text["address"]
    data = bytearray(elf.read_bytes())
    replacement = word(release) & ~(1 << 22)  # swpal w9,w9,[x0] to swpa w9,w9,[x0]
    data[at:at + 4] = replacement.to_bytes(4, "little")
    changed.write_bytes(data)
    control = work / "unpublished"
    other, altered, moved_by, other_base = linked(kit, changed, control)
    need((other_base, moved_by, other.clone, other.start) == (base, delta, machine.clone, machine.start)
         and barriers.placed(control).get(call) == ("_pthread_create", fence, None), "control changed launch")
    control_words, _ = barriers.words(control)
    need(all(control_words[pc] == places[pc] for pc in range(fence, call + 4, 4)), "control changed launcher")
    wrong, site, read = project(other, altered, control_words[fence], sites, observed)
    need(site == release and read == acquire and altered(site) == replacement != word(release),
         "wrong control site or opcode")
    need(wrong == {name: tuple(t.replace(numbers(word(release)), numbers(replacement)) for t in pair)
                   for name, pair in terms.items()}, "control changed more than the release")
    kernel(kit, work, wrong, ("Job.join", "without the release, same replay output"))
    print("PASS handoff (finite evidence, no scheduler or executable theorem)")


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
        sys.exit(f"FAIL handoff: {error}")
