"""Runs the routines beside the LSE instructions that they replace, for operands that overlap.

Each case sets every register, the flags and 16 bytes of memory, runs either the instruction or the
routine as a rewritten program calls it, and prints what is left of all of them. The two have to print
the same. It needs a processor with LSE.
"""
import llsc

SHAPES = (  # what overlaps, rs, rt, rn (31 is sp as a base and the zero register otherwise)
    ("no overlap", 1, 2, 3), ("rs = rt", 1, 1, 3), ("rn = rt", 1, 3, 3), ("rn = rs", 3, 2, 3),
    ("rn = sp", 1, 2, 31), ("rt = 31", 1, 31, 3), ("rs = 31", 31, 2, 3),
    ("x8, x9, x10 as operands", 8, 9, 10), ("x11, x12, x13 as operands", 11, 12, 13),
    ("x13, x14, x15 as operands", 13, 14, 15), ("x15, x15, x8 as operands", 15, 15, 8),
)
ORDERS = ((0, 0), (1, 0), (0, 1), (1, 1))


def overlaps(found):
    """Which of these a decoded atomic of a program has."""
    rs, rt, rn = found[4:]
    has = {"rs = rt": rs == rt, "rn = rt": rn == rt, "rn = rs": rn == rs, "rn = sp": rn == 31,
           "rt = 31": rt == 31, "rs = 31": rs == 31, "x8 to x15 as operands": any(8 <= r <= 15 for r in (rs, rt, rn))}
    return {name for name, holds in has.items() if holds}


def instruction(operation, size, acquire, release, rs, rt, rn):
    name = operation + "a" * acquire + "l" * release + ("b", "h", "", "")[size]
    reg = lambda n: ("x" if size == 3 else "w") + ("zr" if n == 31 else str(n))
    return f"{name} {reg(rs)}, {reg(rt)}, [{'sp' if rn == 31 else f'x{rn}'}]"


def address(register, symbol):
    return [f"adrp {register}, {symbol}", f"add {register}, {register}, :lo12:{symbol}"]


def function(name, middle):
    """void name(void): every register and the flags from `in`, then `middle`, then all of them to `out`."""
    pairs = range(0, 30, 2)
    return ([f".global {name}", f"{name}:", "stp x29, x30, [sp, #-96]!"]
            + [f"stp x{r}, x{r + 1}, [sp, #{(r - 17) * 8}]" for r in range(19, 29, 2)]
            + address("x0", "host") + ["mov x1, sp", "str x1, [x0]"] + address("x0", "arena")
            + ["add x0, x0, #4096", "mov sp, x0"] + address("x30", "in")
            + ["ldr x0, [x30, #240]", "msr nzcv, x0"]
            + [f"ldp x{r}, x{r + 1}, [x30, #{r * 8}]" for r in pairs] + middle + address("x30", "out")
            + [f"stp x{r}, x{r + 1}, [x30, #{r * 8}]" for r in pairs]
            + ["mrs x0, nzcv", "str x0, [x30, #240]", "mov x0, sp", "str x0, [x30, #248]"]
            + address("x0", "host") + ["ldr x0, [x0]", "mov sp, x0"]
            + [f"ldp x{r}, x{r + 1}, [sp, #{(r - 17) * 8}]" for r in range(19, 29, 2)]
            + ["ldp x29, x30, [sp], #96", "ret"])


MAIN = """#include <stdint.h>
#include <stdio.h>
#include <string.h>
uint64_t in[32], out[32], host;
unsigned char arena[8192] __attribute__((aligned(16)));
struct one { void (*run)(void); int rs, rn, size; };
static void show(const struct one *c, int number, int side, int equal, int flags) {
    unsigned char *memory = arena + 4096;
    for (int r = 0; r < 30; r++) in[r] = 0x9e3779b97f4a7c15u * (uint64_t)(r + 1 + number) | 0x8080808080808080u;
    if (c->rn != 31) in[c->rn] = (uint64_t)memory;
    in[30] = (uint64_t)flags << 28;
    for (int i = 0; i < 16; i++) memory[i] = (unsigned char)(0xf0 + i);
    uint64_t compared = c->rs == 31 ? 0 : in[c->rs];
    if (!equal) compared ^= 1;
    memcpy(memory, &compared, (size_t)1 << c->size);
    memset(out, 0, sizeof out);
    c->run();
    printf("%d %d %d %d:", number, side, equal, flags);
    for (int r = 0; r < 32; r++) printf(" %llx", (unsigned long long)out[r]);
    for (int i = 0; i < 16; i++) printf(" %02x", memory[i]);
    printf("\\n");
}
"""


def sources(routine=None):
    """The assembly, the C file and the number of cases. `routine` replaces llsc.routine, for the controls."""
    routine = routine or llsc.routine
    assembly, rows = [".arch armv8.1-a", ".text"], []
    for operation in ("swp", "ldadd", "cas"):
        for size in range(4):
            for acquire, release in ORDERS:
                for _, rs, rt, rn in SHAPES:
                    n = len(rows)
                    found = (operation, size, acquire, release, rs, rt, rn)
                    assembly += function(f"lse{n}", [instruction(*found)])
                    assembly += function(f"llsc{n}", ["str x30, [sp, #-16]!", f"bl body{n}", "ldr x30, [sp], #16"])
                    assembly += [f"body{n}:"] + routine(found)
                    rows.append((n, rs, rn, size))
    c = MAIN + "".join(f"void lse{n}(void); void llsc{n}(void);\n" for n, *_ in rows)
    c += "static const struct one cases[][2] = {\n" + "".join(
        f"{{{{lse{n}, {rs}, {rn}, {size}}}, {{llsc{n}, {rs}, {rn}, {size}}}}},\n" for n, rs, rn, size in rows)
    c += """};
int main(void) {
    for (int n = 0; n < (int)(sizeof cases / sizeof *cases); n++)
        for (int side = 0; side < 2; side++)
            for (int equal = 0; equal < 2; equal++)
                for (int flags = 0; flags < 16; flags += 5) show(&cases[n][side], n, side, equal, flags);
}
"""
    return "\n".join(assembly) + "\n", c, len(rows)


def differing(printed):
    """The number of runs, and the cases where the routine and the instruction left different things."""
    seen, different = {}, set()
    for line in printed.splitlines():
        head, left = line.split(":", 1)
        number, side, equal, flags = head.split()
        if side == "0":
            seen[number, equal, flags] = left
        elif seen.pop((number, equal, flags)) != left:
            different.add(int(number))
    if seen:
        raise llsc.Refused("a case ran with the instruction only")
    return len(printed.splitlines()) // 2, different
