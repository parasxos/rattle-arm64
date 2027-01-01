#!/usr/bin/env python3
# SPDX-License-Identifier: Apache-2.0
"""Compare Darwin clocks, entropy and process behaviour with a native Mac program.

  python3 -B macos/darwin-clocks/check.py PREFIX
"""
import importlib.util
import os
from pathlib import Path
import subprocess
import sys
import tempfile
from unittest.mock import patch

HERE = Path(__file__).resolve().parent
NAMES = ["__error", "_exit", "clock_gettime", "fork", "getentropy", "getpid", "kill", "nanosleep", "posix_spawn",
         "raise", "sigpending", "sigprocmask", "sigwait", "ualarm", "waitpid"]
spec = importlib.util.spec_from_file_location("darwin_check", HERE.parent / "darwin-files/check.py")
shared = importlib.util.module_from_spec(spec)
spec.loader.exec_module(shared)


def check(prefix):
    # link.sh reads RATTLE_OBJECTS as space-separated file names.
    with tempfile.TemporaryDirectory(prefix="rattle-alarm-", dir="/tmp") as work:
        alarm, control = Path(work) / "alarm.o", Path(work) / "control"
        cc = ["xcrun", "clang", "-arch", "arm64", "-mmacosx-version-min=26.0", "-Wall", "-Wextra", "-Werror"]
        subprocess.run([*cc, "-c", HERE / "alarm.c", "-o", alarm], check=True)
        subprocess.run([*cc, HERE / "control.c", alarm, "-o", control], check=True)
        with patch.dict(os.environ, CLOCK_PARENT="only in the parent", RATTLE_OBJECTS=str(alarm)):
            native = subprocess.run([control], check=True, stdout=subprocess.PIPE, text=True, timeout=10)
            # Both outputs must match the same fixed transcript, even if a change affects both programs.
            if native.stdout != (HERE / "expected.txt").read_text():
                sys.exit(f"FAIL: native control printed\n{native.stdout}")
            print("Native control matched expected.txt")
            headers = ["errno.h", "signal.h", "stddef.h", "sys/types.h", "time.h", "unistd.h"]
            shared.check(HERE, NAMES, headers, "sigwait", prefix)


if __name__ == "__main__":
    if len(sys.argv) != 2:
        sys.exit(__doc__)
    check(sys.argv[1])
