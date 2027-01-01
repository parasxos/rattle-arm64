#!/usr/bin/env python3
# SPDX-License-Identifier: Apache-2.0
"""Time the two pinned Apple Silicon kits on separate copies of the frozen inputs."""
import argparse
import hashlib
import json
import os
from pathlib import Path
from datetime import date
import platform
import re
import shutil
import signal
import subprocess
import sys
import tempfile
import time

from compare import proof
from freeze import CASES, HERE, digest, verify

PORTS = ("ours", "mpe")
NAMES = {"hello": "hello.rt", "contract": "wrong.crates", "project": "app.crates",
         "library": "library.crates", "test": "fail.rt"}


STATS = re.compile(r"^real +[0-9.]+\nuser +([0-9.]+)\nsys +([0-9.]+)\n"
                   r" +(\d+) +maximum resident set size", re.M)


def split_stats(text):
    """Keep stderr from the program, even when it contains a timing line."""
    stats = list(STATS.finditer(text))
    if not stats:
        return text, None
    return text[:stats[-1].start()], stats[-1]


def classify(result, text):
    """Interpret just the command we ran. A staging error says nothing about a proof."""
    case, port, mode = (result[k] for k in ("case", "port", "mode"))
    code = result["build"]["exit"]
    result.update(proof=proof(port, mode == "prove", code, text), outcome="failed")
    if port == "mpe" and code:
        if case == "hello" and "--prove needs a .crates file" in text:
            result.update(outcome="single-file proof unsupported", proof="not started")
        elif case == "library" and "$2: unbound variable" in text:
            result.update(outcome="--library expects a directory", proof="not started")
        elif case == "test" and "one CRATES file only" in text:
            result.update(outcome="test command refused", proof="not started")
        elif "rattle-prove: error: no " in text and "/src/lib.rt" in text:
            result.update(outcome="missing staged source", proof="not reached")
        return
    if mode == "unchecked" and code == 0 and port == "ours" and "--unproved" in text:
        result["proof"] = "none (requested)"
    if mode != "prove" and port == "mpe" and case == "hello" and code == 0:
        result["proof"] = "none (formula)"
    if case == "test":
        if code == 1 and "deliberately_wrong: panicked" in text:
            result.update(proof="none (test)", outcome="expected failure")
    elif case == "library":
        if code == 0 and "Checked multiply and the crates below it. No program or verdict." in text:
            result.update(outcome="checked", proof="crate checked")
    elif case == "contract":
        if code == 1 and result["bytes"] is None and "main-returns-goal" in text and (
                "result ≡ 42" in text and "result = 43" in text):
            result.update(outcome="contract rejected", proof="failed obligation")
        elif code == 0 and result["bytes"]:
            result["outcome"] = "built despite false contract"


def timed(cmd, cwd, env, log, timeout):
    start = time.monotonic()
    with subprocess.Popen(["/usr/bin/time", "-lp", *cmd], cwd=cwd, env=env,
                          start_new_session=True, stdin=subprocess.DEVNULL,
                          stdout=subprocess.PIPE, stderr=subprocess.PIPE) as proc:
        try:
            stdout, stderr = proc.communicate(timeout=timeout)
            status = proc.returncode
        except subprocess.TimeoutExpired:
            os.killpg(proc.pid, signal.SIGKILL)
            stdout, stderr = proc.communicate()
            status = "timeout"
    seconds = time.monotonic() - start
    log.write_bytes(stdout + b"\n" + stderr)
    text = stderr.decode(errors="replace")
    text, stats = split_stats(text)
    return dict(exit=status, seconds=round(seconds, 4),
                cpu_seconds=round(float(stats[1]) + float(stats[2]), 3) if stats else None,
                peak_rss_bytes=int(stats[3]) if stats else None,
                stdout_sha256=hashlib.sha256(stdout).hexdigest()), stdout, text


def trial(port, driver, folder, case, mode, edit, log, env):
    explicit = mode == "prove"
    args = [NAMES[case]]
    if case == "test":
        args.insert(0, "test")
    else:
        if explicit:
            args.append("--prove")
        elif mode == "unchecked" and port == "ours":
            args.append("--unproved")
        if case == "library":
            args.append("--library")
        else:
            args += ["-o", "second" if edit else "first"]
    if edit:
        path = folder / "caller.rt"
        text = path.read_text()
        if text.count("twice(5)") != 1:
            raise ValueError("unexpected project source")
        path.write_text(text.replace("twice(5)", "twice(6)"))
    files = {f: digest(folder / f) for f in CASES[case][0]}
    data, stdout, text = timed([driver, *args], folder, env, log, 300)
    result = dict(port=port, case=case, mode=mode, step="edit" if edit else "first",
                  command=args, inputs=files, build=data)
    if files != {f: digest(folder / f) for f in files}:
        raise ValueError(f"{port} changed a source")
    if case not in ("test", "library"):
        binary = folder / args[-1]
        result["bytes"] = binary.stat().st_size if binary.is_file() else None
    classify(result, text + "\n" + stdout.decode(errors="replace"))
    if case not in ("hello", "project") or data["exit"] != 0 or not result["bytes"]:
        return result
    flag = result["proof"]
    run, answer, err = timed([binary], folder, env, log.with_suffix(".run"), 15)
    result["run"] = run
    wanted = b"Hello from a Mac\n" if case == "hello" else (b"12\n" if edit else b"10\n")
    if run["exit"] == 0 and answer == wanted and not err:
        if explicit and not flag.startswith("MIR checked"):
            result["outcome"] = "proof unconfirmed"
        elif mode == "unchecked" and not flag.startswith("none"):
            result["outcome"] = "unchecked mode unconfirmed"
        else:
            result["outcome"] = "matched"
    else:
        result["outcome"] = "wrong output or status"
    return result


def metadata(ours, mpe):
    pin = verify(HERE)
    if not all(p.is_absolute() and p.is_file() and os.access(p, os.X_OK) for p in (ours, mpe)):
        raise ValueError("choose two absolute executable paths")
    if ours.samefile(mpe):
        raise ValueError("drivers must be distinct")
    ours_root = ours.resolve().parents[1]
    source = (ours_root / "libexec/SOURCE").read_text().strip()
    if source != pin["ours"]["source"] or ours_root.name != pin["ours"]["version"]:
        raise ValueError("select the pinned Homebrew release of Rattle ARM64")
    if digest(mpe.parent / "rattle") != "274b46b2d893382dedff5abef9397cde5f6ad26276fe2449c755410e29572f64":
        raise ValueError("unexpected MPE compiler")

    def output(*cmd):
        return subprocess.check_output(cmd, text=True).strip()
    return dict(chip=output("sysctl", "-n", "machdep.cpu.brand_string"),
                memory=output("sysctl", "-n", "hw.memsize"), arch=platform.machine(),
                macos=platform.mac_ver()[0], build=output("sw_vers", "-buildVersion"),
                sdk=output("xcrun", "--show-sdk-version"), sdk_build=output("xcrun", "--show-sdk-build-version"),
                xcode=output("xcodebuild", "-version"), inputs=pin["inputs"],
                versions={k: pin[k] for k in PORTS}, load_1m=os.getloadavg()[0])


def measure(ours, mpe, directory):
    report = dict(date=date.today().isoformat(), machine=metadata(ours, mpe), runs=[])
    if report["machine"]["arch"] != "arm64" or sys.platform != "darwin":
        raise ValueError("use a native Apple Silicon terminal")
    directory.mkdir()
    pairs = [("project", "default"), ("project", "unchecked"), ("project", "prove"),
             ("hello", "default"), ("hello", "unchecked"), ("hello", "prove"),
             ("contract", "default"), ("contract", "prove"),
             ("library", "prove"), ("test", "default")]
    drivers = dict(ours=ours, mpe=mpe)
    with tempfile.TemporaryDirectory() as tmp:
        for i, (case, mode) in enumerate(pairs):
            order = PORTS[::-1] if i % 2 else PORTS
            for port in order:
                driver = drivers[port]
                name = f"{i:02}-{case}-{mode}-{port}"
                root = Path(tmp).resolve() / name
                folder = root / "input"
                home = root / "home"
                folder.mkdir(parents=True)
                home.mkdir()
                env = {"HOME": str(home), "PATH": f"{driver.parent}:/opt/homebrew/bin:/usr/bin:/bin:/usr/sbin:/sbin",
                       "TMPDIR": str(root), "LC_ALL": "C", "LANG": "C"}
                for f in CASES[case][0]:
                    shutil.copyfile(HERE / "fixtures" / f, folder / f)
                for edit in ([False, True] if case == "project" else [False]):
                    log = directory / (name + ("-edit" if edit else "") + ".log")
                    row = trial(port, driver, folder, case, mode, edit, log, env)
                    report["runs"].append(row)
                    (directory / "report.json").write_text(json.dumps(report, indent=2) + "\n")
                    print(name, row["step"], row["outcome"], row["build"]["seconds"], row["proof"], flush=True)
                    if row["outcome"] != "matched":
                        break
                shutil.rmtree(root)


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("--ours", type=Path, required=True)
    cli.add_argument("--mpe", type=Path, required=True)
    cli.add_argument("directory", type=Path, help="new directory for the report and private logs")
    args = cli.parse_args()
    try:
        measure(args.ours, args.mpe, args.directory)
    except (OSError, ValueError, subprocess.SubprocessError) as error:
        cli.exit(1, f"measure: {error}\n")
