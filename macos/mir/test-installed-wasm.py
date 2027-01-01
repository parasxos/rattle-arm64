#!/usr/bin/env python3
# SPDX-License-Identifier: Apache-2.0
"""Compare the staged wasm command to native output from the same kit."""
import argparse
from pathlib import Path
import shutil
import subprocess
import tempfile

ROOT = Path(__file__).resolve().parents[2]


def compare(driver, work, source, expected, status):
    argv = ["Apple Silicon", "--sample", "π"]
    def run(*cmd):
        return subprocess.run(cmd, cwd=work, input=b"", stdout=subprocess.PIPE, timeout=120)

    executable = work / (source + ".native")
    module = source + ".wasm"
    page = source + ".html"
    run(driver, source, "--unproved", "-o", executable).check_returncode()
    native = run(executable, *argv)
    wasm = run(driver, "wasm", source, "--unproved", "--run", "-o", module, "--html", page, "--", *argv)
    for result in (native, wasm):
        if (result.stdout, result.returncode) != (expected, status):
            raise ValueError(f"{source}: {result.args} gave {result.stdout!r} and status {result.returncode}")
    if not (work / module).read_bytes().startswith(b"\0asm") or "PAYLOAD_BASE64" in (work / page).read_text():
        raise ValueError("invalid module or unfilled HTML template")
    print(source, "matches on stdout and status", status)


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("driver", type=Path, help="path to the staged bin/rattle-mac")
    driver = cli.parse_args().driver.absolute()
    with tempfile.TemporaryDirectory(prefix="wasm trial ") as folder:
        work = Path(folder)
        for file in ("app.crates", "main.rt", "square.rt"):
            shutil.copyfile(ROOT / "macos/package/dev/test-example" / file, work / file)
        shutil.copyfile(ROOT / "rattle/tests/programs/inputs/echo/src/main.rt", work / "echo.rt")
        (work / "status.rt").write_text("fn main() -> u8 { 17 }\n")
        refused = subprocess.run([driver, "wasm", "echo.rt", "--run"], cwd=work,
                                 input=b"", capture_output=True, timeout=10)
        if refused.returncode == 0 or b"Add --unproved" not in refused.stderr:
            raise ValueError("expected an explicit request for --unproved")
        compare(driver, work, "echo.rt", "Apple Silicon\n--sample\nπ\n".encode(), 0)
        compare(driver, work, "app.crates", b"25\n", 0)
        compare(driver, work, "status.rt", b"", 17)
