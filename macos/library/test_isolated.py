#!/usr/bin/env python3
# SPDX-License-Identifier: Apache-2.0
"""Race two linked archives and two path-loaded dylibs in one host. Use the same
compiler arguments as build.py with two/tally/tally.crates, or --kit PREFIX for a
preview that includes staticlib --isolated.
"""
import os
from pathlib import Path
import signal
import subprocess
import sys
import tempfile

HERE = Path(__file__).resolve().parent
PROJECT = HERE / "two/tally/tally.crates"
sys.path.insert(0, str(HERE.parent))
import macho


def main():
    if sys.argv[1:2] == ["--kit"]:
        if len(sys.argv) != 3:
            sys.exit("expected --kit PREFIX")
        command = [Path(sys.argv[2]).resolve() / "bin/rattle-mac", "staticlib", "--unproved"]
    else:
        command = [sys.executable, "-B", HERE / "build.py", *sys.argv[1:]]
    with tempfile.TemporaryDirectory(prefix="isolated libraries ") as tmp:
        work = Path(tmp).resolve()
        clang = ["/usr/bin/xcrun", "clang", "-Wall", "-Wextra", "-Werror"]
        flags, dylibs = [], []
        for name in ("blue", "gold"):
            folder = work / name
            subprocess.run([*command, PROJECT,
                            "--isolated", "--name", name, "--dylib", "-o", folder], check=True)
            flags.extend([f"-I{folder}", folder / f"lib{name}.a", *(folder / "link-flags").read_text().split()])
            dylibs.append(folder / f"lib{name}.dylib")
        host, hook = work / "host", work / "recursive.dylib"
        subprocess.run([*clang, HERE / "instances/isolated.c", *flags, "-o", host], check=True)
        subprocess.run([*clang, "-dynamiclib", HERE / "instances/recursive.c", "-o", hook], check=True)

        segments = macho.layout(host, 2)[0]
        for name in ("blue", "gold"):
            for part, protection in macho.PROTECTION.items():
                if segments[f"{part}_{name}"][2] != protection:
                    sys.exit(f"FAIL {name}: wrong permissions for {part}")

        def run(mode, status, stdout, stderr, **env):
            result = subprocess.run([host, mode, *dylibs], capture_output=True, timeout=5,
                                    text=True, env=dict(os.environ, **env))
            if (result.returncode, result.stdout, result.stderr) != (status, stdout, stderr):
                sys.exit(f"FAIL {mode}: {result.returncode}\n{result.stdout}{result.stderr}")

        run("early", -signal.SIGILL, "", "")
        print("PASS starting one archive leaves the other unstarted")
        for _ in range(10):
            run("race", 0, "four totals and four destructor counts\n", "")
        print("PASS 10 races on eight threads, separate totals and thread destructors, two dlclose calls")
        run("nested", 0, "nested start\n", "", DYLD_INSERT_LIBRARIES=str(hook))
        print("PASS a start may start another library")
        for mode in ("static", "dynamic"):
            run(mode, -signal.SIGABRT, "", "rattle library: recursive start\n", DYLD_INSERT_LIBRARIES=str(hook))
            print(f"PASS recursive {mode} start aborted promptly")


if __name__ == "__main__":
    main()
