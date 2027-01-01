#!/usr/bin/env python3
# SPDX-License-Identifier: Apache-2.0
"""Run the original Unix socket control and a bounded Rattle reader on Apple Silicon."""

import argparse
from pathlib import Path
import re
import subprocess
import tempfile

HERE = Path(__file__).resolve().parent
EXPECTED = """idle: timeout, still open
data wakeup: empty read kept the byte
half-close: EOF, reverse direction open
no notification: recovered data and EOF at timeout
256 races: all bytes, then EOF
"""


def control(binary, poll):
    # The control checks for progress at five second intervals. Leave time
    # for two samples after the last round, even when the machine is busy.
    mode = "poll" if poll else "blocking"
    args = [binary, "4"] + (["poll"] if poll else [])
    result = subprocess.run(args, capture_output=True, text=True, timeout=20)
    print(f"C {mode}: {result.stdout.strip()}", flush=True)
    if result.returncode == 0 and re.fullmatch(r"[1-9]\d* rounds, no stall\n", result.stdout):
        return
    if not poll and result.returncode == 1 and re.fullmatch(
        r"round \d+: the reader still sleeps 5 s after shutdown, while another recv gives 0\n", result.stdout
    ):
        print("Reproduced the blocking stall. Testing the workaround.", flush=True)
        return
    raise SystemExit(f"Unexpected C {mode} result ({result.returncode}): {result.stderr}")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("prefix", type=Path, help="installed kit containing bin/rattle-mac")
    args = parser.parse_args()
    with tempfile.TemporaryDirectory(prefix="half-close-") as work:
        c = Path(work) / "lost-end"
        reader = Path(work) / "reader"
        subprocess.run(["cc", HERE.parent / "repeat/lost-end.c", "-o", c], check=True, timeout=60)
        subprocess.run([args.prefix / "bin/rattle-mac", HERE / "half-close.rt", "--unproved", "-o", reader],
                       check=True, timeout=180)
        control(c, False)
        control(c, True)
        result = subprocess.run([reader], capture_output=True, text=True, timeout=15)
        if result.returncode or result.stdout != EXPECTED:
            raise SystemExit(f"Unexpected reader result ({result.returncode}):\n{result.stdout}{result.stderr}")
        print(result.stdout, end="")


if __name__ == "__main__":
    main()
