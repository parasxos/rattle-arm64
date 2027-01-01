"""Replaces the ARMv8.1 atomics of a finished program by ARMv8.0 load-exclusive and store-exclusive loops.

The compiler writes `swp`, `ldadd` and `cas` (and their relatives). Each such word becomes a branch to
a short routine that does the same with `ldxr`/`stxr`. No other word changes, so no branch target
moves. No theorem covers the result: the processor model has no exclusive instructions.

A word is only looked at when it lies in a function of the symbol table, since the gaps between
functions hold data.
"""
import platform, re, struct, subprocess, tempfile
from pathlib import Path


class Refused(Exception):
    pass


# ---- the assembler and the disassembler of this machine ----

def tool(name):
    return ["xcrun", name] if platform.system() == "Darwin" else [name]


def assemble(lines, folder, name, march="armv8-a"):
    """The object file of the ARM64 assembly `lines`, and the numbers of the lines that were refused."""
    source, made = folder / f"{name}.s", folder / f"{name}.o"
    source.write_text("".join(line + "\n" for line in lines))
    if platform.system() == "Darwin":
        command = ["xcrun", "clang", "-target", "aarch64-linux-gnu", f"-march={march}", "-c", source, "-o", made]
    else:
        command = ["as", f"-march={march}", source, "-o", made]
    done = subprocess.run([str(c) for c in command], capture_output=True, text=True)
    refused = {int(n) for n in re.findall(rf"{re.escape(name)}\.s:(\d+):(?:\d+:)? [Ee]rror", done.stderr)}
    if done.returncode and not refused:
        raise Refused(f"the assembler failed: {done.stderr[:500]}")
    return (None if done.returncode else made), refused


def text_words(path):
    data = path.read_bytes()
    for section in Elf(data).sections:
        if section["name"] == ".text":
            chunk = data[section["offset"]:section["offset"] + section["size"]]
            return [w for (w,) in struct.iter_unpack("<I", chunk)]
    raise Refused(f"{path} has no .text")


# ---- ELF ----

class Elf:
    def __init__(self, data):
        if data[:6] != b"\x7fELF\x02\x01" or struct.unpack_from("<H", data, 18)[0] != 183:
            raise Refused("not a 64-bit little-endian AArch64 ELF file")
        phoff, shoff = struct.unpack_from("<QQ", data, 32)
        phsize, phnum, shsize, shnum, shstr = struct.unpack_from("<HHHHH", data, 54)
        self.data, self.reached, self.segments = data, set(), []
        for i in range(phnum):
            at = phoff + i * phsize
            kind, flags, offset, vaddr, _, filesz, memsz, align = struct.unpack_from("<IIQQQQQQ", data, at)
            self.segments.append(dict(at=at, kind=kind, flags=flags, offset=offset, vaddr=vaddr,
                                      filesz=filesz, memsz=memsz))
        raw = [struct.unpack_from("<IIQQQQIIQQ", data, shoff + i * shsize) for i in range(shnum)]
        names = data[raw[shstr][4]:raw[shstr][4] + raw[shstr][5]] if raw else b""
        self.sections = [dict(name=names[r[0]:names.index(b"\0", r[0])].decode(), kind=r[1], addr=r[3],
                              offset=r[4], size=r[5], link=r[6]) for r in raw]
        self.functions = []
        for table in self.sections:
            if table["kind"] == 2:
                for at in range(table["offset"], table["offset"] + table["size"], 24):
                    _, info, _, index, value, size = struct.unpack_from("<IBBHQQ", data, at)
                    if info & 15 == 2 and size:
                        self.functions.append((value, size))
        self.functions.sort()

    def function_offsets(self):
        """The file offset and address of every word of every function."""
        if not self.functions:
            raise Refused("no function symbols, so code can't be told from data")
        text = self.text()
        for value, size in self.functions:
            if value % 4 or size % 4 or not text["addr"] <= value <= text["addr"] + text["size"] - size:
                raise Refused("a function symbol that isn't whole instructions of .text")
            for address in range(value, value + size, 4):
                yield text["offset"] + address - text["addr"], address

    def text(self):
        return next(s for s in self.sections if s["name"] == ".text")

    def code_offsets(self):
        """The same, of the words that are instructions: those that control reaches from a function's
        start. A function of the optimizing level also holds its constants and jump tables."""
        text = self.text()
        shift = text["offset"] - text["addr"]
        word = lambda address: struct.unpack_from("<I", self.data, address + shift)[0]
        signed = lambda value, bits: value - (value >> bits - 1 << bits)
        listed = list(self.function_offsets())
        for value, size in self.functions:
            end, reached, todo = value + size, set(), [value]
            while todo:
                at = todo.pop()
                while value <= at < end and at not in reached:
                    reached.add(at)
                    w = word(at)
                    if w >> 26 == 0x05:  # b
                        at += 4 * signed(w & 0x3ffffff, 26)
                        continue
                    if w >> 26 == 0x25:  # bl, which may call a part of its own function
                        todo.append(at + 4 * signed(w & 0x3ffffff, 26))
                    elif w & 0xff000000 == 0x54000000 or w & 0x7e000000 == 0x34000000:  # b.cond, cbz, cbnz
                        todo.append(at + 4 * signed(w >> 5 & 0x7ffff, 19))
                    elif w & 0x7e000000 == 0x36000000:  # tbz, tbnz
                        todo.append(at + 4 * signed(w >> 5 & 0x3fff, 14))
                    elif w & 0x9f000000 == 0x10000000:  # adr: perhaps of a jump table
                        table = at + 4 * signed(w >> 5 & 0x7ffff, 19) + (w >> 29 & 3)
                        entry = table
                        while table % 4 == 0 and value <= entry < end:
                            target = table + signed(word(entry), 32)
                            if target % 4 or not value <= target < end:
                                break
                            todo.append(target)
                            entry += 4
                    elif w & 0xfffffc1f in (0xd65f0000, 0xd61f0000) or w & 0xffe0001f == 0xd4200000 \
                            or w >> 16 == 0:  # ret, br, brk, udf
                        break
                    at += 4
            self.reached |= reached
        return [(offset, address) for offset, address in listed if address in self.reached]


# ---- which words to replace, and by what ----

def decode(word):
    """(operation, size, acquire, release, rs, rt, rn) of an LSE atomic, or None."""
    size, rs, rn, rt = word >> 30, word >> 16 & 31, word >> 5 & 31, word & 31
    if word & 0xbfa07c00 == 0x08207c00:
        raise Refused(f"a 16-byte compare and swap ({word:#010x}): the compiler has no 128-bit atomics")
    if word & 0x3fa07c00 == 0x08a07c00:
        return "cas", size, word >> 22 & 1, word >> 15 & 1, rs, rt, rn
    if word & 0x3f200c00 == 0x38200000:
        acquire, release, operation = word >> 23 & 1, word >> 22 & 1, word >> 12 & 15
        # The compiler emits `ldadd` (0) and `swp` (8). Another one is refused, not guessed.
        if operation not in (0, 8):
            raise Refused(f"an atomic with no rewrite here ({word:#010x})")
        return ("swp" if operation else "ldadd"), size, acquire, release, rs, rt, rn
    return None


def like_an_atomic(word):
    try:
        return decode(word) is not None
    except Refused:
        return True


def atomics_of(elf, data):
    """The file offset, address and word of each atomic. A word that looks like one and that no branch
    reaches is refused: it may be a constant, which must not change, or code, which must."""
    reached = {address for _, address in elf.code_offsets()}
    sites = []
    for offset, address in elf.function_offsets():
        word = struct.unpack_from("<I", data, offset)[0]
        if like_an_atomic(word):
            if address not in reached:
                raise Refused(f"the word {word:#010x} at {address:#x} looks like an atomic, and no branch reaches it")
            decode(word)
            sites.append((offset, address, word))
    return sites


def routine(found):
    """The ARMv8.0 instructions that do what the decoded atomic does. Entered with x30 saved at [sp]."""
    operation, size, acquire, release, rs, rt, rn = found
    if 30 in (rs, rt, rn):
        raise Refused("an atomic on x30, which holds the way back")
    # Five registers that the atomic doesn't name, out of eight, and one to fill the last pair.
    old, new, status, spare, address = [r for r in range(8, 16) if r not in (rs, rt, rn)][:5]
    w = "x" if size == 3 else "w"
    suffix = ("b", "h", "", "")[size]
    reg = lambda n: f"{w}zr" if n == 31 else f"{w}{n}"
    lines = [f"stp x{old}, x{new}, [sp, #-48]!", f"stp x{status}, x{spare}, [sp, #16]",
             f"str x{address}, [sp, #32]"]
    # The base may be sp, which is 64 lower here than at the atomic.
    lines.append(f"add x{address}, sp, #64" if rn == 31 else f"mov x{address}, x{rn}")
    load = f"{'ldaxr' if acquire else 'ldxr'}{suffix} {w}{old}, [x{address}]"
    store = lambda value: f"{'stlxr' if release else 'stxr'}{suffix} w{status}, {value}, [x{address}]"
    if operation == "cas":
        narrow = ("uxtb", "uxth")[size] if size < 2 else None
        lines.append(f"{narrow} w{spare}, {reg(rs)}" if narrow else f"mov {w}{spare}, {reg(rs)}")
        lines += ["1:", load, f"eor {w}{new}, {w}{old}, {w}{spare}", f"cbnz {w}{new}, 2f",
                  store(reg(rt)), f"cbnz w{status}, 1b", "2:"]
        result = rs
    else:
        lines += ["1:", load]
        if operation == "swp":
            value = reg(rs)
        else:
            value = f"{w}{new}"
            lines.append(f"add {value}, {w}{old}, {reg(rs)}")
        lines += [store(value), f"cbnz w{status}, 1b"]
        result = rt
    # Acquire and release together is how the compiler asks for a full barrier (a SeqCst fence is a
    # swap on a local), and an exclusive pair alone isn't one.
    if acquire and release:
        lines.append("dmb ish")
    if result != 31:
        lines.append(f"mov {w}{result}, {w}{old}")
    lines += [f"ldp x{status}, x{spare}, [sp, #16]", f"ldr x{address}, [sp, #32]",
              f"ldp x{old}, x{new}, [sp], #48", "ret"]
    return lines


# ---- Linux: the ELF file ----

def branch(source, target, link=False):
    distance = (target - source) // 4
    if not -(1 << 25) <= distance < 1 << 25:
        raise Refused("a routine is out of a branch's reach")
    return (0x94000000 if link else 0x14000000) | distance & 0x3ffffff


def routines(atomics, folder):
    """For each distinct atomic word, the words of its routine."""
    made = {}
    for number, word in enumerate(sorted(atomics)):
        path, refused = assemble(routine(decode(word)), folder, f"routine{number}")
        if refused:
            raise Refused(f"a routine that ARMv8.0 can't assemble, for {word:#010x}")
        made[word] = text_words(path)
    return made


def rewrite_elf(data, folder, use_tail=True):
    """The program with ARMv8.0 atomics, and the number of atomics replaced. `use_tail` is for the check."""
    elf = Elf(data)
    sites = atomics_of(elf, data)
    if not sites:
        return data, 0
    bodies = routines({w for _, _, w in sites}, folder)
    loads = [s for s in elf.segments if s["kind"] == 1]
    code = next(s for s in loads if s["flags"] == 5)
    first = loads[0]
    out = bytearray(data)
    # Free room: the zeros after .text inside its segment, and after the read-only data, whose
    # segment then has to be executable too.
    def room(segment):
        start, end = segment["offset"], segment["offset"] + segment["filesz"]
        used = max(s["offset"] + s["size"] for s in elf.sections
                   if s["kind"] not in (0, 8) and start <= s["offset"] < end)
        used = (used + 15) & ~15
        if any(data[used:end]) or segment["memsz"] != segment["filesz"]:
            raise Refused("the padding of a segment isn't free")
        return [used, end, segment["vaddr"] - segment["offset"], segment]
    rooms = ([room(code)] if use_tail else []) + [room(first)]

    def take(words):
        for region in rooms:
            if region[0] + 4 * len(words) <= region[1]:
                at = region[0]
                region[0] += 4 * len(words)
                if region[3] is first:
                    struct.pack_into("<I", out, first["at"] + 4, first["flags"] | 1)
                return at, at + region[2]
        raise Refused(f"no room for the routines of {len(sites)} atomics in this program's segments")

    entry = {}
    for word, body in bodies.items():
        at, address = take(body)
        struct.pack_into(f"<{len(body)}I", out, at, *body)
        entry[word] = address
    keep, restore = 0xf81f0ffe, 0xf84107fe  # str x30, [sp, #-16]!  and  ldr x30, [sp], #16
    for offset, address, word in sites:
        at, here = take([0] * 4)
        struct.pack_into("<4I", out, at, keep, branch(here + 4, entry[word], True), restore,
                         branch(here + 12, address + 4))
        struct.pack_into("<I", out, offset, branch(address, here))
    return bytes(out), len(sites)


# ---- macOS: the assembly that the compiler writes ----

def rewrite_mac(text, image, folder):
    """The Mac assembly with ARMv8.0 atomics. `image` is the Linux ELF file of the same program: it has
    the function symbols, and its .text has to be the same words."""
    elf = Elf(image)
    section = next(s for s in elf.sections if s["name"] == ".text")
    words = [w for (w,) in struct.iter_unpack("<I", image[section["offset"]:section["offset"] + section["size"]])]
    inside = {(address - section["addr"]) // 4 for _, address, _ in atomics_of(elf, image)}
    head, mark, rest = text.partition(".section __RTEXT,__text,regular,pure_instructions\n.p2align 2\n")
    if not mark:
        raise Refused("the assembly has no code section")
    lines = rest.split("\n")
    at = number = 0
    sites = []
    while at < len(words):
        line = lines[number]
        if line.startswith(".long "):
            word = int(line[6:])
            if word != words[at]:
                raise Refused(f"the Mac code differs from the Linux code at instruction {at}")
            if at in inside:
                sites.append((number, word))
            at += 1
        elif line.startswith("b "):
            at += 1
        elif not line.endswith(":") and not line.startswith(".globl "):
            raise Refused(f"an unknown line of code: {line[:60]}")
        number += 1
    extra = [".section __TEXT,__rat_llsc,regular,pure_instructions", ".p2align 2"]
    names = {}
    for word in sorted({w for _, w in sites}):
        names[word] = f"L_llsc_body{len(names)}"
        body, local = routine(decode(word)), names[word]
        extra.append(f"{local}:")
        extra += body
    for index, (number, word) in enumerate(sites):
        lines[number] = f"b L_llsc{index}\nL_llsc_back{index}:"
        extra += [f"L_llsc{index}:", "str x30, [sp, #-16]!", f"bl {names[word]}", "ldr x30, [sp], #16",
                  f"b L_llsc_back{index}"]
    body, data_mark, data = "\n".join(lines).partition(".section __RDATA,__data")
    if not data_mark:
        raise Refused("the assembly has no data section")
    return head + mark + body + "\n".join(extra) + "\n" + data_mark + data, len(sites)


# ---- the opcode search ----

# Branches and address arithmetic: all of ARMv8.0, and their text depends on where they stand.
PC_RELATIVE = ((0x7c000000, 0x14000000), (0xff000010, 0x54000000), (0x7e000000, 0x34000000),
               (0x7e000000, 0x36000000), (0x1f000000, 0x10000000), (0x3b000000, 0x18000000))


def newer_than_v8_0(words, folder):
    """The words that an ARMv8.0 assembler doesn't take back, each with the disassembler's text."""
    asked = sorted({w for w in words if not any(w & m == v for m, v in PC_RELATIVE)})
    path, refused = assemble([f".inst {w:#010x}" for w in asked], folder, "words", "armv8-a")
    dump = subprocess.run(tool("objdump") + ["-d", "--no-show-raw-insn"]
                          + (["--mattr=+all"] if platform.system() == "Darwin" else []) + [str(path)],
                          capture_output=True, text=True, check=True).stdout
    shown = [m.group(2) for m in re.finditer(r"^\s*([0-9a-f]+):\s+(.*)$", dump, re.M)]
    if platform.system() != "Darwin":
        # GNU objdump shows words it can't name as .inst, and adds comments.
        shown = [re.sub(r"\s*//.*", "", s) for s in shown]
    if len(shown) != len(asked):
        raise Refused(f"the disassembler showed {len(shown)} lines for {len(asked)} words")
    text = [re.sub(r"\s*<[^>]*>", "", s).replace("\t", " ") for s in shown]
    unnamed = {i for i, s in enumerate(shown) if "<unknown>" in s or s.startswith((".inst", ".word"))}
    good = [i for i in range(len(asked)) if i not in unnamed]
    path, refused = assemble([text[i] for i in good], folder, "back")
    bad = unnamed | {good[n - 1] for n in refused}
    if bad:
        rest = [i for i in good if i not in bad]
        path, again = assemble([text[i] for i in rest], folder, "back")
        if again:
            raise Refused("the assembler refused a second time")
        good = rest
    bad |= {i for i, w in zip(good, text_words(path)) if w != asked[i]}
    return {asked[i]: text[i] or "unnamed" for i in sorted(bad)}


def function_words(data):
    elf = Elf(data)
    return [struct.unpack_from("<I", data, offset)[0] for offset, _ in elf.code_offsets()]


def code_and_routines(before, after):
    """The words to search in a rewritten Linux program: its functions, and every word that the rewrite
    put into what was padding."""
    words = function_words(after)
    end = len(words)
    elf = Elf(before)
    for segment in (s for s in elf.segments if s["kind"] == 1 and s["flags"] & 2 == 0):
        for at in range(segment["offset"], segment["offset"] + segment["filesz"] - 3, 4):
            old, new = before[at:at + 4], after[at:at + 4]
            if old == bytes(4) and new != old:
                words.append(struct.unpack("<I", new)[0])
    return words, len(words) - end
