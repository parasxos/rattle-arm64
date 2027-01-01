#!/usr/bin/env python3
# SPDX-License-Identifier: Apache-2.0
"""Check scoped writes to stderr, positive short replies, join and panic on Apple Silicon."""
import argparse
from dataclasses import dataclass
from hashlib import sha256
from itertools import combinations
import os
from pathlib import Path
import re
import signal
import subprocess
import sys

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent))
import common

MESSAGE = b"panicked: worker\n"
ROOTS = ["reconcile", "realize", "early", "forbidden"]


def nat(n):
    return f"(\\nat {n})"


def buf(data):
    value = "nil"
    for x in reversed(data):
        value = f"(byte {nat(x)} {value})"
    return value


@dataclass(frozen=True)
class Write:
    actor: str
    fd: int
    count: int
    request: bytes

    def term(self):
        return f"write {self.actor} {nat(self.fd)} {buf(self.request)} {nat(self.count)}"


def log(events):
    value = events[-1]
    for event in reversed(events[:-1]):
        head = event.term() if isinstance(event, Write) else event
        value = f"({head} {value})"
    return value


def witness(events, output, phase, a=b"AB", b=b"CD", child="live"):
    """Build a candidate. The kernel checks it against the entire log and independent stderr."""
    if phase == "failing" and not b:
        proof = witness(events, output, "reporting", a, MESSAGE, child)
        return f"(report {buf(a)} {log(events)} {buf(output)} {proof})"
    event, *rest = events
    if isinstance(event, Write):
        n = event.count
        piece = event.request[:n]
        args = f"{phase} {nat(piece[0])} {buf(piece[1:])}"
        if event.actor == "parent":
            a = a[n:]
            head = f"left {args} {buf(a)} {buf(b)} {child}"
        else:
            b = b[n:]
            head = f"right {args} {buf(a)} {buf(b)}"
        proof = witness(rest, output[n:], phase, a, b, child)
        return f"({head} {log(rest)} {buf(output[n:])} {proof})"
    if event == "thread_exit":
        proof = witness(rest, output, phase, a, b, "gone")
        return f"(ended {buf(a)} {log(rest)} {buf(output)} {proof})"
    if event.startswith("join "):
        ending = "after" if "thread_exit" in rest else f"(stop {child})"
        return f"(received {child} {log(rest)} {ending})"
    return f"(abort {buf(a)})"


def observe(program, probe, order, panic):
    env = dict(os.environ, DYLD_INSERT_LIBRARIES=str(probe))
    env.pop("WRITERS_ORDER", None)
    if order:
        env["WRITERS_ORDER"] = order
    run = subprocess.run([program], input=b"!" if panic else b"", env=env, capture_output=True, timeout=10)
    expected = -signal.SIGILL if panic else 0
    common.need(run.returncode == expected, f"unexpected status {run}")
    events = []
    for line in run.stdout.decode("ascii").splitlines():
        fields = line.split()
        if fields == ["thread", "0"]:
            events.append("thread_exit")
        elif fields == ["exit", "1", "0"]:
            events.append(f"(exit_group {nat(0)})")
        else:
            actor, fd, count, data = fields
            event = Write({"P": "parent", "W": "worker"}[actor], int(fd), int(count), bytes.fromhex(data))
            common.need(0 < event.count <= len(event.request), f"unexpected write {event}")
            # Only this call consumes the joined result. Join itself is inferred.
            if event.actor == "parent" and event.request == b"J":
                events.append(f"join {nat(event.request[0])}")
            events.append(event)
    if panic:
        events.append(f"(signal {nat(-run.returncode)})")
    else:
        common.need(events and events[-1] == f"(exit_group {nat(0)})", "missing process exit")
    if order:
        writes = [e for e in events if isinstance(e, Write)]
        trace = "".join(chr(e.request[0]) if isinstance(e, Write) else "E" for e in events
                        if isinstance(e, Write) or e == "thread_exit")
        caps = {2: 1, len(MESSAGE): 10}
        common.need(trace == order and all(e.count == caps.get(len(e.request), len(e.request))
                                           for e in writes), "short write schedule diverged")
    print(order or "free", repr(run.stderr), "pthread_exit" if "thread_exit" in events else "no pthread_exit",
          "SIGILL" if panic else "exit 0")
    return events, run.stderr, "failing" if panic else "normal"


def claim(name, events, output, phase, proof):
    args = f"{buf(MESSAGE)} {phase} {buf(b'AB')} {buf(b'CD')}"
    full = f"{args} live {log(events)} {buf(output)}"
    return (f'\n"{name}.run" : Run {full}\n"{name}.run" = {proof}\n'
            f'"{name}.stream" : Stream {args} {buf(output)}\n'
            f'"{name}.stream" = reconcile {full} "{name}.run"\n')


def kernel(kit, work, claims, roots, control=None):
    trial = work / "observed.core.antt"
    trial.write_text((HERE / "Writers.core.antt").read_text() + claims)
    show = [arg for root in roots for arg in ("--show", root)]
    done = subprocess.run([kit / "bin/antt-core", "--kernel", "new", "--allow-native-ext", "nat",
                           *show, trial], text=True, capture_output=True, timeout=30)
    text = done.stdout + done.stderr
    if control:
        reason = re.search(r'"Control.run": (?:[0-9]+:[0-9]+: )?(IndexMismatch|TypeMismatch):', text)
        common.need(done.returncode == 1 and reason and "passed" not in text.splitlines(), text[-1000:])
        print("refused", control, reason[1])
    else:
        common.need(done.returncode == 0 and done.stdout.splitlines()[-1:] == ["passed"]
                    and text.count("; axioms: none") == len(roots), text[-1000:])
        print("kernel accepted", ", ".join(ROOTS), "and", (len(roots) - len(ROOTS)) // 2,
              "native schedules without axioms")


def check(kit, work):
    program = common.build(kit, HERE / "main.rt", work / "writers")
    probe = work / "probe.dylib"
    common.run("xcrun", "clang", "-O1", "-arch", "arm64", "-Wall", "-Wextra", "-Werror", "-dynamiclib",
               HERE / "probe.c", "-o", probe)
    common.run("/usr/bin/codesign", "--verify", "--strict", program)
    print(common.host(), "unproved baseline", (kit / "SOURCE").read_text().strip())
    print("Mach-O SHA256", sha256(program.read_bytes()).hexdigest())

    # Enumerate all C(4,2) byte shuffles independently of the certificate.
    trials = {"Free": observe(program, probe, None, False)}
    for positions in combinations(range(4), 2):
        a, b = iter("AB"), iter("CD")
        order = "".join(next(a if i in positions else b) for i in range(4)) + "J"
        # Observe exit before the parent starts, and after the parent's
        # first write. Else hold the detached worker until process exit.
        schedule = {"CDABJ": "CDEABJ", "ACDBJ": "ACDEBJ"}.get(order, order)
        trials[order] = observe(program, probe, schedule, False)
        common.need(trials[order][1] == order.encode(), f"missing shuffle {order}")
    trials["Panic"] = observe(program, probe, "CDpABw", True)
    trials["Cut"] = observe(program, probe, "ACDpw", True)

    claims = ""
    roots = ROOTS.copy()
    for name, trial in trials.items():
        claims += claim(name, *trial, witness(*trial))
        roots += [name + ".run", name + ".stream"]
    kernel(kit, work, claims, roots)

    def refuse(label, trial, events, output):
        altered = claim("Control", events, output, trial[2], witness(*trial))
        kernel(kit, work, altered, ["Control.run"], label)

    normal = trials["ABCDJ"]
    events, output, _ = normal
    moved = events.copy()
    moved.insert(2, moved.pop(moved.index(f"join {nat(74)}")))
    refuse("join before CD with unchanged stderr", normal, moved, output)
    changed = events.copy()
    changed[0] = Write("parent", 2, 2, b"AB")
    refuse("full reply in place of short reply", normal, changed, output)
    exited = trials["CDABJ"]
    premature = exited[0].copy()
    premature.insert(1, premature.pop(premature.index("thread_exit")))
    refuse("thread exit before retry", exited, premature, exited[1])
    panic = trials["Panic"]
    refuse("missing panic byte", panic, panic[0], panic[1][:-1])
    refuse("wrong process status", normal, [*events[:-1], f"(exit_group {nat(1)})"], output)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--kit", help="installed Apple Silicon kit prefix")
    args = parser.parse_args()
    try:
        with common.scratch() as folder:
            check(common.kit(args.kit).resolve(strict=True), folder)
    except (common.Failed, ValueError, subprocess.SubprocessError) as error:
        parser.exit(1, f"writers: {error}\n")
