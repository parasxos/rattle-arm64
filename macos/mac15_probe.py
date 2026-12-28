"""Temporary: why macOS 15 kills a program with a Rattle library, and which link it accepts."""
import os, re, subprocess, sys, time
from pathlib import Path
import test_collisions as tc
import macho
case = tc.LibraryTests("test_unchecked")
case.setUp()
work = case.work
def sh(*a, **k):
    r = subprocess.run([*map(str, a)], capture_output=True, text=True, **k)
    return r.returncode, (r.stdout + r.stderr).strip()
print(sh("sw_vers")[1]); print(sh("xcrun", "ld", "-v")[1])
case.build("plain")
flags = (case.out / "link-flags").read_text().split()
source = work / "host.c"
source.write_text(f'#include "names.h"\nint main(void) {{ {case.CALLS["plain"]} }}\n')
lib = case.out / "libnames.a"
only = [f for f in flags if "segprot" in f]
def shifted(base):
    return [re.sub("0x[0-9a-f]+", lambda at: hex(int(at[0], 16) - 0x101000000 + base), f) for f in flags]
def segments(p):
    text = sh("otool", "-l", p)[1]
    out, seg = [], {}
    for line in text.splitlines():
        w = line.split()
        if w[:2] == ["cmd", "LC_SEGMENT_64"]: seg = {}
        if len(w) >= 2 and w[0] in ("segname", "vmaddr", "vmsize", "fileoff", "filesize", "maxprot", "initprot") and seg is not None:
            seg[w[0]] = w[1]
            if w[0] == "initprot":
                out.append(" ".join(seg.get(k, "?") for k in ("segname", "vmaddr", "vmsize", "fileoff", "filesize", "maxprot", "initprot"))); seg = None
    return out
def answer(program):
    process = subprocess.Popen([program], stdin=subprocess.DEVNULL)
    try: code = process.wait(20)
    except subprocess.TimeoutExpired: process.kill(); process.wait(); code = "no end"
    return code, process.pid & 0x7f ^ 0x1f
def attempt(name, *args, after=(), show=True):
    program = work / name.replace(" ", "_").replace("/", "_")
    r = sh("xcrun", "clang", "-arch", "arm64", source, f"-I{case.out}", *args, "-o", program)
    print(f"\n=== {name}: link {r[0]} {r[1][:600]}")
    if r[0]: return
    for step in after: print("  after:", *step, sh(*step, program))
    print("  verify:", sh("codesign", "--verify", "--strict", program))
    if show: print("  " + "\n  ".join(segments(program)))
    got = [answer(program) for _ in range(2)]
    print("  RESULT", name, got, "RIGHT" if all(a == b for a, b in got) else "WRONG")
attempt("as it is", lib, *flags)
attempt("classic", lib, *flags, "-Wl,-ld_classic")
attempt("no addresses", lib, *only)
attempt("no addresses classic", lib, *only, "-Wl,-ld_classic")
attempt("signed again", lib, *flags, after=[("codesign", "-f", "-s", "-")])
attempt("no fixup chains", lib, *flags, "-Wl,-no_fixup_chains")
attempt("near", lib, *shifted(0x100100000))
attempt("nearer", lib, *shifted(0x100020000))
attempt("no uuid data const", lib, *flags, "-Wl,-no_data_const")
attempt("target 26", lib, *flags, "-mmacosx-version-min=26.0")
attempt("no compact unwind", lib, *flags, "-Wl,-no_compact_unwind")
attempt("rx max rwx", lib, *[f for f in flags if "segaddr" in f])
attempt("dylib", case.out / "libnames.dylib", f"-Wl,-rpath,{case.out}")
print("dylib segments\n  " + "\n  ".join(segments(case.out / "libnames.dylib")))
# The parts padded to their distances, as macho.py does for LLD, and no addresses.
try:
    folder = work / "pad"; folder.mkdir()
    made = macho.assemble(work / "image.s", folder, macho.sdk())
    tc.library.plain_text_section(made)
    padded = work / "libpadded.a"
    print(sh("cp", lib, padded), sh("ar", "d", padded, "rattle.o"), sh("ar", "q", padded, made), sh("ranlib", padded))
    print("flags", flags)
    attempt("padded", padded, *only)
    attempt("padded classic", padded, *only, "-Wl,-ld_classic")
    attempt("padded without segprot", padded)
    attempt("padded dead strip", padded, *only, "-Wl,-dead_strip")
    lld = work / "ld64.lld"; lld.symlink_to(macho.find_lld())
    attempt("padded lld", padded, *only, f"-fuse-ld={lld}")
    wide = work / "libwide.dylib"
    print(sh("xcrun", "clang", "-arch", "arm64", "-dynamiclib", f"-Wl,-force_load,{padded}", *only,
             "-install_name", f"@rpath/{wide.name}", "-Wl,-exported_symbol,_process_code", "-o", wide))
    attempt("padded dylib", wide, f"-Wl,-rpath,{work}")
except Exception as error:
    print("PADDED", repr(error))
# The same flags without the runtime at all.
plain = work / "plain.c"
plain.write_text("int main(void) { return 3; }\n")
image = work / "only.s"
image.write_text('.section __RRO,__const\n.byte 0\n.section __RTEXT,__text,regular,pure_instructions\nnop\n.section __RDATA,__data\n.byte 0\n')
for name, extra in (("bare with addresses", flags), ("bare without", only)):
    program = work / name.replace(" ", "_")
    print("\n===", name, sh("xcrun", "clang", "-arch", "arm64", plain, image, *extra, "-Wl,-no_compact_unwind", "-o", program))
    print("  " + "\n  ".join(segments(program)))
    if program.exists(): print("  RESULT", name, subprocess.run([program]).returncode)
if not os.environ.get('GITHUB_ACTIONS'):
    case.doCleanups()
    sys.exit()
time.sleep(8)
for folder in (Path.home() / "Library/Logs/DiagnosticReports", Path("/Library/Logs/DiagnosticReports")):
    for i, path in enumerate(sorted(folder.glob("*.ips"), key=os.path.getmtime)[-3:]):
        text = path.read_text(errors="replace")
        print("\nREPORT", path.name)
        for key in ("termination", "exception", "vmRegionInfo", "vmSummary", "faultingThread"):
            at = text.find(f'"{key}"')
            if at >= 0: print(" ", text[at:at + 500].replace("\n", " "))
print(sh("sudo", "log", "show", "--last", "3m", "--style", "compact", "--predicate",
         'process == "kernel" AND (eventMessage CONTAINS "as_it_is" OR eventMessage CONTAINS "CODE SIGNING" OR eventMessage CONTAINS "mach-o" OR eventMessage CONTAINS "exec" OR eventMessage CONTAINS "bare_with" OR eventMessage CONTAINS "load")')[1][-6000:])
case.doCleanups()
