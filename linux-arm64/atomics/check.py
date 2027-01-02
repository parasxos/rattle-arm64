#!/usr/bin/env python3
"""Checks the choice of atomics: both modes, both targets, and ARMv8.0 alone under QEMU.

    python3 -B linux-arm64/atomics/check.py --kit KIT --container NAME [--folder DIR] [--record FILE]

Runs on an Apple Silicon Mac. KIT is the installed Mac package's folder, NAME a running ARM64 Linux
container with qemu-aarch64-static. No proof is checked.
"""
import argparse, collections, json, platform, re, struct, subprocess, sys, tempfile
from pathlib import Path

sys.dont_write_bytecode = True
import build, llsc, operands

HERE = Path(__file__).resolve().parent
PROGRAMS = ("hello", "files", "widths", "tls", "tcp")
CPU = "cortex-a53"
EXPECTED = {
    "hello": "hello\n",
    "files": "read 20000 same true\nentries 1\ngone true\n",
    "widths": "".join(
        f"u{bits} add {320024 % 2**bits} release {960072 % 2**bits} swap true cas {320024 % 2**bits} wrong 0\n"
        for bits in (8, 16, 32, 64)),
    "tls": "threads [100, 10100, 20100, 30100, 40100, 50100, 60100, 70100]\nmain 100\n",
    "tcp": "client 499500\nserver 499500\n",
}


def fail(message):
    sys.exit(f"FAIL: {message}")


def must(condition, message):
    if not condition:
        fail(message)


class Container:
    def __init__(self, name, below):
        self.name = name
        self.folder = self.run("mktemp", "-d", "-p", below).stdout.decode().strip()
        must(self.folder, f"no new folder below {below} in the container")

    def run(self, *words, data=None):
        command = ["docker", "exec", "-i", self.name, *words]
        return subprocess.run(command, input=data, capture_output=True, timeout=600)

    def program(self, path, *prefix):
        """(exit code, output) of the program in a new folder of its own, on two processors."""
        there = f"{self.folder}/{path.name}"
        done = self.run("sh", "-c", f"cat > {there} && chmod +x {there}", data=path.read_bytes())
        must(done.returncode == 0, "the program didn't reach the container")
        where = self.run("mktemp", "-d", "-p", self.folder).stdout.decode().strip()
        done = self.run("sh", "-c", 'cd "$0" && exec taskset -c 0,1 nice -n 19 timeout 300 "$@"', where, *prefix, there)
        return done.returncode, done.stdout.decode(errors="replace")


def counts(words, folder):
    """How many instructions of the words there are of each kind that matters."""
    path, refused = llsc.assemble([f".inst {w:#010x}" for w in words], folder, "count", "armv8-a")
    dump = subprocess.run(["xcrun", "objdump", "-d", "--no-show-raw-insn", "--mattr=+all", str(path)],
                          capture_output=True, text=True, check=True).stdout
    names = collections.Counter(m.group(1) for m in re.finditer(r"^\s*[0-9a-f]+:\s+(\S+)", dump, re.M))
    group = lambda pattern: sum(n for name, n in names.items() if re.fullmatch(pattern, name))
    return {"instructions": len(words),
            "lse": sum(1 for w in words if llsc.decode(w)),
            "load_exclusive": group(r"lda?x[rp][bh]?"),
            "store_exclusive": group(r"stl?x[rp][bh]?"),
            "dmb": group("dmb")}


# Starts the program, then stops and continues it until it ends. Only a stop that the kernel shows
# (state T) is counted.
STOPPING = """
nice -n 19 "$@" > output & p=$!
sleep 0.01
n=0
while kill -STOP $p 2>/dev/null; do
    i=0
    while s=; { read -r _ _ s _ < /proc/$p/stat; } 2>/dev/null; [ "$s" != T ] && [ "$s" != Z ] && [ -n "$s" ] && [ $i -lt 10000 ]; do
        i=$((i+1))
    done
    [ "$s" = T ] && n=$((n+1))
    kill -CONT $p
    [ "$s" = Z ] && break
    # A moment to run in, with no process to start.
    i=0
    while [ $i -lt 1000 ]; do i=$((i+1)); done
done
wait $p
echo "$? $n"
cat output
"""
STOPPED = 300


def stopped(linux, path, *prefix):
    """(exit code, stops, output) of the program, stopped over and over while it runs."""
    there = f"{linux.folder}/{path.name}"
    done = linux.run("sh", "-c", f"cat > {there} && chmod +x {there}", data=path.read_bytes())
    must(done.returncode == 0, "the program didn't reach the container")
    where = linux.run("mktemp", "-d", "-p", linux.folder).stdout.decode().strip()
    done = linux.run("sh", "-c", 'cd "$0" && exec taskset -c 0,1 timeout 500 sh -c "$@"', where,
                     STOPPING, "sh", *prefix, there)
    head, _, output = done.stdout.decode(errors="replace").partition("\n")
    code, count = map(int, head.split())
    return code, count, output


def run_operands(linux, work, routine=None):
    assembly, c, cases = operands.sources(routine)
    for name, text in (("cases.s", assembly), ("cases.c", c)):
        done = linux.run("sh", "-c", f"cat > {linux.folder}/{name}", data=text.encode())
        must(done.returncode == 0, f"{name} didn't reach the container")
    done = linux.run("sh", "-c", 'cd "$0" && nice -n 19 gcc -O1 -static cases.c cases.s -o cases && nice -n 19 ./cases',
                     linux.folder)
    must(done.returncode == 0, f"the operand cases: {done.stderr.decode()[-1000:]}")
    runs, different = operands.differing(done.stdout.decode())
    return cases, runs, different


LSE = re.compile(r"(casp?|swp|(ld|st)(add|clr|eor|set|smax|smin|umax|umin))(al|a|l)?[bh]?")


def whole_mac_file(path, inside):
    """Every LSE mnemonic that otool shows in a section of the linked Mac file that holds instructions,
    counted by section and symbol. The runtime and Clang's members that were linked in are there too.
    Also the number of such words of the program's image that are data: its words outside the
    functions, whose indices `inside` has."""
    def otool(*words):
        return subprocess.run(["otool", *words, str(path)], capture_output=True, text=True, check=True).stdout

    sections, found, data = [], collections.Counter(), 0
    for block in otool("-l").split("\nSection\n")[1:]:
        # The first of each name: the next load command follows a segment's last section.
        field = {}
        for line in block.splitlines():
            field.setdefault(*(line.split() + ["", ""])[:2])
        if int(field["flags"], 16) & 0x80000400:
            sections.append((field["segname"], field["sectname"], int(field["size"], 16)))
    for segment, section, size in sections:
        symbol, shown = "(no symbol)", 0
        for line in otool("-v", "-s", segment, section).splitlines()[2:]:
            if line.endswith(":"):
                symbol = line[:-1]
                continue
            shown += 1
            words = line.split()
            if len(words) > 1 and LSE.fullmatch(words[1]):
                if segment == "__RTEXT" and shown - 1 not in inside:
                    data += 1
                    continue
                found[f"{segment},{section} {symbol}"] += 1
        must(shown == size // 4, f"otool showed {shown} of the {size // 4} words of {segment},{section}")
    must(("__RTEXT", "__text") in [s[:2] for s in sections] and ("__TEXT", "__text") in [s[:2] for s in sections],
         f"a code section is missing: {sections}")
    return found, data


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--kit", type=Path, required=True)
    parser.add_argument("--container", required=True)
    parser.add_argument("--folder", default="/tmp", help="where in the container to make a new folder")
    parser.add_argument("--record", type=Path, help="write the CPU configuration and the counts here")
    args = parser.parse_args()
    must(platform.system() == "Darwin" and platform.machine() == "arm64", "this check runs on an Apple Silicon Mac")
    kit = args.kit.resolve()
    linux = Container(args.container, args.folder)
    temporary = tempfile.TemporaryDirectory()
    work = Path(temporary.name).resolve()
    qemu = ("qemu-aarch64-static", "-cpu", CPU)
    record = {"cpu": CPU, "emulator": linux.run(qemu[0], "--version").stdout.decode().splitlines()[0],
              "command": " ".join(qemu), "kernel": linux.run("uname", "-r").stdout.decode().strip(),
              "machine": "a Linux container in a virtual machine on an Apple Silicon Mac", "programs": {}}

    def made(name, program, **choice):
        out = work / name
        count = build.build(kit, HERE / f"{program}.rt", out, **choice)
        return out, count

    # The portable programs, in both modes, on this processor and on an emulated Cortex-A53.
    built = {}
    for level in ("dev", "O3"):
        for program in PROGRAMS:
            lse, _ = made(f"{program}-{level}-lse", program, level=level)
            portable, count = made(f"{program}-{level}-llsc", program, atomics="llsc", level=level)
            built[program, level] = lse, portable
            before, after = lse.read_bytes(), portable.read_bytes()
            want = (0, EXPECTED[program])
            for what, path, prefix in (("lse", lse, ()), ("llsc", portable, ()), ("llsc on " + CPU, portable, qemu)):
                got = linux.program(path, *prefix)
                must(got == want, f"{program} {level} {what}: {got}")
            words, added = llsc.code_and_routines(before, after)
            newer = llsc.newer_than_v8_0(words, work)
            must(not newer, f"{program} {level}: newer than ARMv8.0: {list(newer.values())[:5]}")
            shown = counts(words, work)
            must(shown["lse"] == 0, f"{program} {level}: an LSE atomic is left")
            record["programs"][f"{program} {level}"] = {"atomics_rewritten": count, "llsc": shown,
                                                         "lse_build": counts(llsc.function_words(before), work)}
            print(f"ok {program} {level}: same output in lse, llsc and llsc on {CPU}; {count} atomics rewritten, "
                  f"{len(words)} instructions all ARMv8.0")

    # Every atomic and width that the compiler writes was there to be rewritten, and ran.
    seen = {llsc.decode(w)[:2] for w in llsc.function_words(built["widths", "dev"][0].read_bytes()) if llsc.decode(w)}
    want = {(operation, size) for operation in ("swp", "ldadd", "cas") for size in range(4)}
    must(want <= seen, f"widths.rt doesn't reach {sorted(want - seen)}")
    print("ok swp, ldadd and cas of 8, 16, 32 and 64 bits are all in widths.rt")

    # The second place for routines, when the padding after .text is full.
    data = built["widths", "dev"][0].read_bytes()
    other = work / "widths-rodata"
    other.write_bytes(llsc.rewrite_elf(data, work, use_tail=False)[0])
    got = linux.program(other, *qemu)
    must(got == (0, EXPECTED["widths"]), f"routines after the read-only data: {got}")
    print(f"ok routines after the read-only data run on {CPU}")

    # A stop between the two exclusives takes the reservation away, and the loop has to repeat.
    stop_lse, _ = made("stop-lse", "stop")
    stop_llsc, _ = made("stop-llsc", "stop", atomics="llsc")
    total = 8 * 6_000_000
    expected = f"add {total} cas {total} byte {total % 256} swap true\n"
    record["stops"] = {}
    for what, path, prefix in (("llsc", stop_llsc, ()), ("llsc on " + CPU, stop_llsc, qemu)):
        code, count, output = stopped(linux, path, *prefix)
        must((code, output) == (0, expected), f"stopped {what}: exit {code}, {output}")
        must(count >= STOPPED, f"stopped {what}: only {count} stops, {STOPPED} wanted")
        record["stops"][what] = count
        print(f"ok {what}: the counters are right after {count} stops while it ran")

    # The operands that the compiler writes, and every overlap on the routines themselves.
    emitted = collections.Counter()
    for path, _ in built.values():
        for word in llsc.function_words(path.read_bytes()):
            if llsc.decode(word):
                emitted.update(operands.overlaps(llsc.decode(word)))
    record["operand overlaps in the built programs"] = dict(sorted(emitted.items()))
    print(f"ok overlaps that the built programs have: {', '.join(sorted(emitted)) or 'none'}")
    cases, runs, different = run_operands(linux, work)
    must(not different, f"routine and instruction differ in cases {sorted(different)[:10]}")
    print(f"ok {cases} instructions and their routines leave the same registers, flags, sp and memory in {runs} runs")

    def wide(found):
        lines = llsc_routine(found)
        return [re.sub(r"^uxt[bh] (w\d+), (w\w+)$", r"mov \1, \2", line) for line in lines]

    llsc_routine = llsc.routine
    _, _, different = run_operands(linux, work, wide)
    must(different, "a cas that compares a byte with a whole register wasn't seen")
    print(f"refused: a sub-word cas with no zero extension differs in {len(different)} cases")

    # Controls.
    code, _ = linux.program(built["widths", "dev"][0], *qemu)
    must(code == 132, f"the lse build should die of SIGILL on {CPU}, and ended with {code}")
    print(f"refused: the lse build on {CPU} dies of an illegal instruction")

    words = llsc.function_words(data)
    newer = llsc.newer_than_v8_0(words, work)
    must(newer and all(re.match(r"(swp|ldadd|cas)", t) for t in newer.values()), f"search of the lse build: {newer}")
    sites = [o for o, _ in llsc.Elf(data).code_offsets() if llsc.decode(struct.unpack_from("<I", data, o)[0])]
    left = bytearray(built["widths", "dev"][1].read_bytes())
    left[sites[0]:sites[0] + 4] = data[sites[0]:sites[0] + 4]
    newer = llsc.newer_than_v8_0(llsc.code_and_routines(data, bytes(left))[0], work)
    must(len(newer) == 1 and re.match(r"(swp|ldadd|cas)", next(iter(newer.values()))), f"one atomic left: {newer}")
    print(f"refused: one atomic left in place is found: {next(iter(newer.values()))}")
    others = llsc.newer_than_v8_0([0xd503201f, 0x88dffc20, 0x38bfc020, 0x4e829420, 0x2e808c00], work)
    must(len(others) == 3, f"of three later instructions that aren't atomics, and two of ARMv8.0: {others}")
    print("refused: the search also names " + ", ".join(t.split()[0] for t in others.values()))

    # A constant inside a function that looks like an atomic isn't rewritten: the file is refused.
    elf = llsc.Elf(data)
    reached = {a for _, a in elf.code_offsets()}
    offset = next(o for o, a in elf.function_offsets() if a not in reached)
    odd = bytearray(data)
    odd[offset:offset + 4] = data[sites[0]:sites[0] + 4]
    try:
        llsc.rewrite_elf(bytes(odd), work)
        fail("a constant that looks like an atomic was rewritten")
    except llsc.Refused as error:
        must("no branch reaches it" in str(error), str(error))
        print(f"refused: {error}")

    # A store that isn't exclusive loses updates, so the contended totals must differ.
    real = llsc.routine

    def torn(found):
        lines = []
        for line in real(found):
            store = re.fullmatch(r"stl?xr([bh]?) (w\d+), (\w+), (\[x\d+\])", line)
            if store:
                lines += [f"str{store[1]} {store[3]}, {store[4]}", f"mov {store[2]}, #0"]
            else:
                lines.append(line)
        return lines

    llsc.routine = torn
    broken, _ = made("widths-torn", "widths", atomics="llsc")
    llsc.routine = real
    code, output = linux.program(broken)
    must(output != EXPECTED["widths"], "plain stores gave the right totals, so the program can't tell")
    print(f"refused: plain stores in place of exclusive ones give other totals (exit {code})")

    # The explicit choice, on both targets.
    source = HERE / "widths.rt"
    base = ["--kit", str(kit), "--unproved", str(source)]
    for target, suffix in (("aarch64-linux", ""), ("aarch64-macos", ".s")):
        outputs = []
        for i, choice in enumerate(([], ["--atomics", "lse"])):
            # The same name in two folders: the name is part of what the compiler writes.
            (work / f"{target}-{i}").mkdir()
            out = work / f"{target}-{i}" / f"widths{suffix}"
            build.main(base + ["-o", str(out), "--target", target] + choice)
            outputs.append(out.read_bytes())
        must(outputs[0] == outputs[1], f"{target}: the default isn't the explicit lse build")
        print(f"ok {target}: no --atomics and --atomics lse give the same {len(outputs[0])} bytes")

    def command(*words):
        return subprocess.run([sys.executable, "-B", str(HERE / "build.py"), *words], capture_output=True, text=True)

    for words, reason in ((base + ["-o", str(work / "no"), "--atomics", "lse2"], "invalid choice: 'lse2'"),
                          (base + ["-o", str(work / "no"), "--atomics", ""], "invalid choice: ''"),
                          (base + ["-o", str(work / "no"), "--target", "x86_64-linux"], "invalid choice: 'x86_64-linux'"),
                          (["--kit", str(kit), str(source), "-o", str(work / "no"), "--atomics", "llsc"],
                           "llsc is an unproved build mode")):
        done = command(*words)
        must(done.returncode != 0 and reason in done.stderr and not (work / "no").exists(), done.stderr)
        print(f"refused: {reason}")

    for choice in ("lse", "llsc"):
        out, count = made(f"mac-{choice}", "widths", target="aarch64-macos", atomics=choice)
        done = subprocess.run([out], capture_output=True, text=True, timeout=120)
        must((done.returncode, done.stdout) == (0, EXPECTED["widths"]), f"macOS {choice}: {done.stdout}{done.stderr}")
        print(f"ok aarch64-macos {choice}: the contended totals are the same")
    record["LSE in the whole Mac file"] = {}
    for level in ("dev", "O3"):
        left, data = {}, {}
        twin = llsc.Elf(built["widths", level][0].read_bytes())
        inside = {(a - twin.text()["addr"]) // 4 for _, a in twin.function_offsets()}
        for choice in ("lse", "llsc"):
            out, _ = made(f"whole-{level}-{choice}", "widths", target="aarch64-macos", atomics=choice, level=level)
            left[choice], data[choice] = whole_mac_file(out, inside)
        must(left["lse"], f"{level}: the search finds no atomic in the default build")
        must(not left["llsc"], f"{level}: LSE left in the Mac file: {dict(left['llsc'])}")
        record["LSE in the whole Mac file"][level] = {"default": sum(left["lse"].values()), "llsc": 0,
                                                     "data words that read as LSE": data["llsc"]}
        print(f"ok aarch64-macos {level}: otool shows {sum(left['lse'].values())} LSE instructions in the default "
              f"file and none in the llsc file; {data['llsc']} data words of the image read like one")
    assembly, count = made("mac.s", "widths", target="aarch64-macos", atomics="llsc")
    text = assembly.read_text()
    code = text.partition("__RTEXT,__text")[2].partition(".section __RDATA")[0]
    twin = llsc.Elf(built["widths", "dev"][0].read_bytes())
    inside = {(a - twin.text()["addr"]) // 4 for _, a in twin.code_offsets()}
    at, words = 0, []
    for line in code.split(".section __TEXT")[0].splitlines():
        if line.startswith((".long ", "b ")):
            if line.startswith(".long ") and at in inside:
                words.append(int(line[6:]))
            at += 1
    newer = llsc.newer_than_v8_0(words, work)
    must(not newer, f"the Mac code: {list(newer.values())[:5]}")
    # The written instructions, the stubs and the routines, too.
    written = [line for line in text.splitlines() if not line.startswith((".byte", ".long", "//", ".zerofill", ".quad"))]
    done = subprocess.run(["xcrun", "clang", "-arch", "arm64", "-march=armv8-a", "-c", "-x", "assembler", "-",
                           "-o", str(work / "written.o")], input="\n".join(
        l for l in written if "_rat_image" not in l) + "\n", capture_output=True, text=True)
    must(done.returncode == 0, f"the written lines of the Mac code: {done.stderr[:500]}")
    record["programs"]["widths dev, aarch64-macos"] = {"atomics_rewritten": count, "llsc": counts(words, work)}
    print(f"ok aarch64-macos: {len(words)} instructions of the program's functions are all ARMv8.0")

    if args.record:
        args.record.write_text(json.dumps(record, indent=1) + "\n")
    print(f"PASS (left in the container: {linux.folder})")


if __name__ == "__main__":
    main()
