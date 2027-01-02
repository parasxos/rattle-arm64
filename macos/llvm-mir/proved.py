#!/usr/bin/env python3
# SPDX-License-Identifier: Apache-2.0
"""One proved build that the command has to accept, and a false contract that it has to refuse.

usage: proved.py CLI WRITER KIT WORK CACHE

CLI is a hosted rattle, WRITER its rattle-native, KIT an installed kit's libexec folder, for the
logic libraries, WORK a new folder and CACHE a folder for the proofs of the standard library, which
may exist. The program is macos/package/dev/host/exit-example. The steps are those of that folder's
proof.py, on the sources of this checkout, with two threads where it asks for five. The first run
proves the standard library, which takes about an hour.
"""
import hashlib
from pathlib import Path
import shutil
import subprocess
import sys

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
DEV = HERE.parent / "package/dev/host"
sys.path[:0] = [str(DEV), str(HERE.parent)]
import cross
import proof

EXAMPLE = DEV / "exit-example/answer.rt"
TRUE, FALSE = "ensures { result ≡ 42 }", "ensures { result ≡ 43 }"


def main():
    if len(sys.argv) != 6:
        sys.exit(__doc__)
    cli, writer, kit, work, cache = (Path(a).resolve() for a in sys.argv[1:])
    work.mkdir()
    share = work / "share"
    # proof.py refuses a symlink in a proof tree, and the library has some.
    shutil.copytree(ROOT / "rattle/library", share / "library")
    shutil.copytree(kit / "share/rattle/logic", share / "logic")
    (share / "host").mkdir()
    shutil.copy(DEV / "Lib.antt", share / "host/Lib.antt")
    # proof.py names its records after the compiler's bytes and those of the kernel next to it. So
    # this wrapper holds the digests of the command and its dylib, and no path, which lets a second
    # build of the same command reuse the proofs, and no other.
    (work / "cli").symlink_to(cli.parent, target_is_directory=True)
    digests = [hashlib.sha256((cli.parent / n).read_bytes()).hexdigest()
               for n in (cli.name, "librattle_bridge.dylib")]
    two = work / "two-threads"
    two.write_text(f"""#!{sys.executable}
# {" ".join(digests)}
import os, sys
cli = os.path.join(os.path.dirname(os.path.abspath(__file__)), "cli", "{cli.name}")
words = sys.argv[1:]
if "--threads" in words:
    words[words.index("--threads") + 1] = "2"
os.execv(cli, [cli, *words])
""")
    two.chmod(0o700)
    # proof.py names its records after the compiler and the kernel that lies next to it.
    shutil.copy(kit / "bin/antt-core", work / "antt-core")
    cache.mkdir(mode=0o700, exist_ok=True)

    def check(label, text):
        folder = work / label
        folder.mkdir()
        (folder / "app.rt").write_text(text)
        crates = [(n, share / "library" / n / "src/lib.rt", list(d)) for n, d in cross.LIBRARY.items()]
        crates.append(("app", folder / "app.rt", ["core", "std"]))
        proof.verify(two, share, crates, folder, executable="app.elf", projects={}, jobs=1, cache=cache)
        return folder

    text = EXAMPLE.read_text()
    if text.count(TRUE) != 1:
        sys.exit("FAIL: the example's contract isn't there once")
    folder = check("true", text)
    subprocess.run([writer, "--image", folder / "app.elf", "-o", folder / "app"], check=True)
    status = subprocess.run([folder / "app"]).returncode
    if status != 42:
        sys.exit(f"FAIL: the proved program exits with {status}")
    print("proved and accepted: the program exits with 42")
    try:
        check("false", text.replace(TRUE, FALSE))
    except subprocess.CalledProcessError as error:
        step, name = error.cmd[1], error.cmd[3]
        if (step, name) != ("theorem", "app") or (work / "false/app.elf").exists():
            sys.exit(f"FAIL: control: refused at {step} {name}")
        print("control refused, a false contract: the theorem step of app fails, and no program is written")
    else:
        sys.exit("FAIL: control: a false contract was accepted")


if __name__ == "__main__":
    main()
