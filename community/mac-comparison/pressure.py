#!/usr/bin/env python3
# SPDX-License-Identifier: Apache-2.0
"""Observe system memory pressure during one installed Mac scenario run. Nothing is sent."""
import argparse
import ctypes
import json
import os
from pathlib import Path
import platform
import re
import sys
import tempfile
import threading
import time

# XNU kern_memorystatus_notify.c exports the dispatch pressure level as a uint32_t.
KEY = b"kern.memorystatus_vm_pressure_level"
LEVELS = {1: "normal", 2: "warning", 4: "critical"}
PERIOD = 0.5


def reader():
    call = ctypes.CDLL("/usr/lib/libSystem.B.dylib").sysctlbyname
    call.argtypes = [ctypes.c_char_p, ctypes.POINTER(ctypes.c_uint32),
                     ctypes.POINTER(ctypes.c_size_t), ctypes.c_void_p, ctypes.c_size_t]
    call.restype = ctypes.c_int

    def read():
        value = ctypes.c_uint32()
        size = ctypes.c_size_t(ctypes.sizeof(value))
        if call(KEY, ctypes.byref(value), ctypes.byref(size), None, 0) or size.value != ctypes.sizeof(value):
            return None
        return LEVELS.get(value.value)

    return read


def summary(start, end, samples):
    counts = dict.fromkeys(LEVELS.values(), 0)
    previous = start
    largest, missed = 0, 0
    for at, level in samples:
        if not start <= at <= end:
            continue
        if level not in counts:
            missed += 1
            continue
        counts[level] += 1
        largest = max(largest, at - previous)
        previous = at
    return dict(seconds=round(end - start, 3), samples=counts, unavailable=missed,
                largest_gap_seconds=round(max(largest, end - previous), 3))


def observe(read, action):
    stop = threading.Event()
    samples = []

    def sample():
        while not stop.wait(PERIOD):
            level = read()
            samples.append((time.monotonic(), level))

    thread = threading.Thread(target=sample)
    thread.start()
    start = time.monotonic()
    try:
        result = action()
    finally:
        end = time.monotonic()
        stop.set()
        thread.join()
    return result, summary(start, end, samples)


def scenarios(prefix, read):
    """Reuse the installed scenario checks. Only fixed fields can enter the local report."""
    sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "macos/package/dev"))
    import first_result

    prefix = prefix.resolve(strict=True)
    source = (prefix / "libexec/SOURCE").read_text().strip()
    if not re.fullmatch("[a-f0-9]{40}", source):
        raise ValueError("unrecognised kit")
    hw = first_result.hardware()
    if not re.fullmatch(r"Apple M[1-9][0-9]*(?: Pro| Max| Ultra)?", hw["chip"]):
        hw["chip"] = "unknown"
    if not re.fullmatch(r"[0-9]+(?:\.[0-9]+){1,2}", hw["macos"]):
        raise ValueError("unrecognised system")
    report = {key: hw[key] for key in ("chip", "machine", "github_actions", "arch", "page_bytes",
                                       "memory_bytes", "macos")}
    with tempfile.TemporaryDirectory() as tmp:
        work = Path(tmp).resolve()
        args = prefix, work, os.environ.copy()
        (elapsed, _), hello = observe(read, lambda: first_result.check(*args))
        extra, other = observe(read, lambda: first_result.scenarios(*args))
    if extra != dict(library="multiply checked", live_state=10, live_events=["building", "activated", "stopped"]):
        raise ValueError("unexpected scenario result")
    version = prefix.name if re.fullmatch(r"[0-9]+\.[0-9]+\.[0-9]+", prefix.name) else None
    return dict(**report, version=version, source=source, checked=True, first_result_seconds=round(elapsed, 3),
                library="multiply checked", live_state=10, interval_seconds=PERIOD,
                system_pressure=dict(checked_hello=hello, library_and_live=other))


def main():
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("--scenarios", type=Path, metavar="INSTALLED_PREFIX",
                     help="run the checked example, library and AppKit click once using this installation")
    args = cli.parse_args()
    if sys.platform != "darwin" or platform.machine() != "arm64":
        cli.error("requires native Apple Silicon")
    read = reader()
    initial = read()
    if initial is None:
        cli.exit(1, "System memory pressure is unavailable. No scenarios ran.\n")
    if args.scenarios is None:
        print(json.dumps({"probe_only": True, "system_pressure": initial}))
        return
    # The original checks can print diagnostic paths and subprocess output.
    # Silence their stderr, including that inherited by the live helper.
    saved = os.dup(2)
    try:
        with open(os.devnull, "w") as quiet:
            os.dup2(quiet.fileno(), 2)
            result = scenarios(args.scenarios, read)
    except Exception:
        result = None
    finally:
        os.dup2(saved, 2)
        os.close(saved)
    if result is None:
        cli.exit(1, "Installed scenarios failed. No pressure report.\n")
    print(json.dumps(result, indent=2))


if __name__ == "__main__":
    main()
