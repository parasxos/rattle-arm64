#!/usr/bin/env python3
# SPDX-License-Identifier: Apache-2.0
"""support.py KIT DIR: build the compiler's support crates through LLVM and run a smoke test.

KIT is a Rattle installation for this Mac, DIR a folder that doesn't exist yet. The crates are those
under compiler/mir, std and the libraries below it included. smoke.rt uses them; native Rattle's
build of the same file has to print the same."""
import shutil
import sys
import time
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import lower


def main():
    if len(sys.argv) != 3:
        sys.exit(__doc__)
    prefix, work = Path(sys.argv[1]).resolve(), Path(sys.argv[2]).resolve()
    kit = prefix if (prefix / "bin/rattle-host").is_file() else prefix / "libexec"
    work.mkdir()
    started = time.time()
    smoke = work / "smoke.rt"
    shutil.copyfile(HERE / "smoke.rt", smoke)
    units = lower.units_of("compiler/mir")
    below = ["core", "std", "goal_lemmas", "std_lemmas", "limits", "base", "stack", "encoding", "mir"]
    units.append({"name": "smoke", "deps": below, "path": smoke})
    server = lower.dumper(kit, work / "dumper")
    files = lower.mir(kit, units, work / "mir")
    printed = work / "mir.txt"
    printed.write_text(lower.run([server, "print", *files], work))
    serve = [str(server), "layouts", *map(str, files)]

    out = work / "llvm"
    out.mkdir()
    builder, modules, counts = lower.translate(printed, serve, out)
    missing = lower.inventory(builder)
    (work / "missing.tsv").write_text("kind\tdetail\tfunctions\texample\n" + "\n".join(missing) + "\n")
    print(f"missing operations: {len(builder.missing)} places, {len(missing)} kinds, in {work}/missing.tsv")
    program = lower.link(lower.objects(modules), out, lower.main_of(builder, "smoke"))
    said = lower.run([program], out, 60)

    # Native Rattle's build of the same file, from the same sources.
    lines = [f"{u['name']} {u['name']}/src/lib.rt {' '.join(d for d in u['deps'] if d != 'core')}"
             for u in units[:-1] if u["name"] not in lower.cross.LIBRARY]
    native = work / "native"
    native.mkdir()
    for unit in units[:-1]:
        if unit["name"] not in lower.cross.LIBRARY:
            shutil.copytree(unit["path"].parent, native / unit["name"] / "src")
    shutil.copyfile(smoke, native / "smoke.rt")
    lines.append(f"smoke smoke.rt {' '.join(d for d in below if d != 'core')}")
    (native / "smoke.crates").write_text("\n".join(lines) + "\n")
    lower.run([kit / "bin/rattle-mac", native / "smoke.crates", "-o", native / "smoke",
               *lower.unproved.words(kit)], native)
    wanted = lower.run([native / "smoke"], native, 60)
    print(said, end="")
    if said != wanted:
        sys.exit(f"FAIL: native Rattle prints\n{wanted}")
    print("same as native Rattle")

    # Controls: one constant of one support function changed, and one operation that doesn't exist.
    def hash_prime(text):
        start = text.index('Name { text: "base::item::hash_byte"')
        end = text.index("\nfunction ", start)
        section = text[start:end]
        if "1099511628211" not in section:
            sys.exit("FAIL: control: hash_byte has no prime")
        return text[:start] + section.replace("1099511628211", "1099511628213") + text[end:]

    for label, edit, expect in (("a changed constant in base", hash_prime, "differs"),
                                ("an unknown statement in base", unknown, "refused")):
        there = work / f"control-{expect}"
        there.mkdir()
        other, again, _ = lower.translate(printed, serve, there, edit)
        same = [m for m in again if m.stem == "base"]
        kept = [out / f"{m.stem}.o" for m in again if m.stem != "base"]
        binary = lower.link([*kept, *lower.objects(same)], there, lower.main_of(other, "smoke"))
        done = lower.subprocess.run([str(binary)], capture_output=True, text=True, timeout=60)
        if expect == "differs":
            if done.returncode or done.stdout == said:
                sys.exit(f"FAIL: control, {label}: {done.returncode} {done.stdout!r}")
            print(f"control differs, {label}: {done.stdout.splitlines()[0]}")
        else:
            if done.returncode != 126 or "statement: Nonsense" not in done.stderr:
                sys.exit(f"FAIL: control, {label}: {done.returncode} {done.stderr!r}")
            print(f"control refused, {label}: {done.stderr.strip()}")
    print(f"PASS in {time.time() - started:.0f} s. Nothing here is proved.")


def unknown(text):
    start = text.index('Name { text: "base::item::hash_byte"')
    end = text.index("\nfunction ", start)
    section = text[start:end]
    at = section.index("\n0 ")
    return text[:start] + section[:at] + "\n0 Nonsense(0)" + section[at:] + text[end:]


if __name__ == "__main__":
    main()
