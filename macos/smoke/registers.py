# SPDX-License-Identifier: Apache-2.0
"""Find the instructions of an ARM64 program that name X18, the register that Apple's platforms reserve."""
import re
import subprocess

OBJDUMP = ("xcrun", "objdump")
LINE = re.compile(r"^\s*([0-9a-f]+):\s+([0-9a-f]{8})\s+(.*)$")
# V18, Q18 and the like are other registers, and 0x18 and #18 are numbers.
RESERVED = re.compile(r"(?<![\w.#$])[xw]18(?!\w)")


def named(text):
    """Whether an instruction names X18 or W18, leaving out comments and the names of symbols."""
    return bool(RESERVED.search(re.sub(r"<[^>]*>", "", re.split(r";|//", text, maxsplit=1)[0])))


def disassemble(program, command=OBJDUMP):
    """Every word of the sections that hold instructions, as LLVM decodes it: (address, word, text)."""
    with subprocess.Popen([*command, "-d", program], stdout=subprocess.PIPE, text=True) as process:
        for line in process.stdout:
            match = LINE.match(line)
            if match:
                yield int(match[1], 16), match[2], match[3]
    if process.returncode:
        raise ValueError(f"objdump exited {process.returncode} on {program.name}")


def scan(program, functions=(), text=(0, 0), command=OBJDUMP):
    """Count the program's words and list those that name X18.

    A Rattle program has tables between its functions, which `objdump` decodes as if they were instructions.
    `text` is the first address and the size of that part, and `functions` has the same of each function in it.
    What is in `text` and in no function is a table. Everything else, like the runtime, counts as instructions."""
    ranges = [(start, start + size) for start, size in sorted(functions)]
    if any(end > start for (_, end), (start, _) in zip(ranges, ranges[1:])):
        raise ValueError("overlapping functions")
    found = {"words": 0, "function_words": 0, "undecoded_function_words": 0, "table_words": 0,
             "x18": [], "x18_in_tables": []}
    at = 0
    for address, word, shown in disassemble(program, command):
        found["words"] += 1
        while at < len(ranges) and address >= ranges[at][1]:
            at += 1
        inside = at < len(ranges) and address >= ranges[at][0]
        table = not inside and text[0] <= address < text[0] + text[1]
        found["table_words"] += table
        if inside:
            found["function_words"] += 1
            found["undecoded_function_words"] += "<unknown>" in shown
        if named(shown):
            found["x18_in_tables" if table else "x18"].append(f"{address:#x}: {word} {' '.join(shown.split())}")
    if found["function_words"] * 4 != sum(end - start for start, end in ranges):
        raise ValueError(f"objdump left out functions of {program.name}")
    return found
