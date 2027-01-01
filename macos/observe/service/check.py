#!/usr/bin/env python3
# SPDX-License-Identifier: Apache-2.0
"""Check arbitrary prefixes of a UDP relay and replay native examples on Apple Silicon."""
import argparse
import errno
from hashlib import sha256
import json
import os
from pathlib import Path
import re
import socket
import subprocess
import sys

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent))
import common

MODEL = (HERE / "Service.core.antt").read_text()


def digest(path):
    return sha256(path.read_bytes()).hexdigest()


def build(kit, work):
    app, record, mir = (work / name for name in ("app", "record.json", "app.mir"))
    common.run(kit / "bin/rattle-mac", HERE / "app.crates", "--record", record, "--keep-mir", mir, "-o", app)
    expected = json.loads((HERE / "record.json").read_bytes())
    common.need(json.loads(record.read_bytes()) == expected and expected["file_check"]
                and digest(app) == expected["inputs"]["output"]
                and digest(mir) == expected["inputs"]["verdict.mir"]
                and digest(HERE / "main.rt") == expected["inputs"]["source/app"],
                "the service differs from the checked build")
    common.run("/usr/bin/codesign", "--verify", "--strict", app)
    print(common.host(), "MIR checked, signed baseline", digest(app))
    probe = work / "probe.dylib"
    common.run("xcrun", "clang", "-O1", "-arch", "arm64", "-Wall", "-Wextra", "-Werror",
               "-dynamiclib", HERE / "probe.c", "-o", probe)
    return app, probe


def observe(app, probe, packets, status, expected, *, cap=None, readonly=False):
    env = dict(os.environ, DYLD_INSERT_LIBRARIES=str(probe))
    env.pop("RELAY_CAP", None)
    if cap is not None:
        env["RELAY_CAP"] = str(cap)
    sink = app.parent / "empty"
    sink.touch()
    with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as rx, \
            socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as tx, sink.open("rb") as file:
        for sock in (rx, tx):
            sock.bind(("127.0.0.1", 0))
        rx.connect(tx.getsockname())
        rx.setblocking(False)
        for packet in packets:
            common.need(tx.sendto(packet, rx.getsockname()) == len(packet), "incomplete datagram")
        done = subprocess.run([app], env=env, stdin=rx, stdout=file if readonly else subprocess.PIPE,
                              stderr=subprocess.PIPE, timeout=10)
        if status == 0:
            common.need(rx.recv(16) == b"tail", "read past shutdown")
    lines = done.stderr.decode("ascii").splitlines()
    out = sink.read_bytes() if readonly else done.stdout
    common.need(done.returncode == status and lines[-1:] == [f"exit {status}"] and out == expected,
                f"unexpected native result {done}")
    print(len(lines), "events", repr(out), lines[-2], lines[-1])
    return lines, out


def nat(n):
    return f"(\\nat {n})"


def stream(data):
    value = "nil"
    for x in data:
        value = f"(put {value} {nat(x)})"
    return value


def payload(data):
    constructor = {1: "one", 2: "two"}[len(data)]
    return f"({constructor} {' '.join(map(nat, data))})"


def event(line):
    tag, *args = line.split()
    if tag == "shutdown":
        common.need(not args, "unexpected shutdown fields")
        return tag
    if tag in ("send", "packet"):
        last = payload(bytes.fromhex(args.pop()))
        return f"({tag} " + "".join(nat(int(x)) + " " for x in args) + last + ")"
    return f"({tag} " + " ".join(nat(int(x)) for x in args) + ")"


def log(lines):
    t = "start"
    for line in lines:
        t = f"(step {t} {event(line)})"
    return t


def witness(lines, output):
    """Propose constructors. Run checks exact arguments and independently collected stdout."""
    proof, reason, sent, offset = "initial", "clean", b"", 0
    for i, line in enumerate(lines):
        tag, *args = line.split()
        prior = f"{log(lines[:i])} {stream(output[:offset])}"
        if tag == "ask":
            head = f"request {prior}"
        elif tag == "packet":
            head = f"receive {prior} {payload(bytes.fromhex(args[0]))}"
        elif tag == "shutdown":
            head = f"finish {prior}"
        elif tag == "receiveError":
            head, reason = f"lost {prior} {nat(int(args[0]))}", "failedRead"
        elif tag == "send":
            sent = bytes.fromhex(args[1])
            head = f"offer {prior} {payload(sent)}"
        elif tag == "writeError":
            head = f"refused {prior} {payload(sent)} {nat(int(args[0]))}"
            reason = f"(failedWrite {payload(sent)})"
        elif tag == "wrote":
            n = int(args[0])
            if not n:
                head, reason = f"stalled {prior} {payload(sent)}", f"(failedWrite {payload(sent)})"
            elif n == len(sent):
                head = f"full {prior} {payload(sent)}"
            else:
                head = f"short {prior} {nat(sent[0])} {nat(sent[1])}"
            offset += n
        elif tag == "exit":
            head = f"end {prior} {reason}"
        else:
            raise ValueError(f"unexpected event {line}")
        proof = f"({head} {proof})"
    return f"(stopped {reason})", proof


def claim(name, trial, *, lines=None, output=None):
    q, proof = witness(*trial)
    t = log(trial[0] if lines is None else lines)
    b = stream(trial[1] if output is None else output)
    return (f'\n"{name}" : Run {t} {q} {b}\n"{name}" = {proof}\n'
            f'"{name}.bytes" : Same (input {t}) (account {b} {q})\n'
            f'"{name}.bytes" = safety {t} {q} {b} "{name}"\n')


def kernel(kit, work, source, roots, refuse=None):
    path = work / "relay.core.antt"
    path.write_text(source)
    show = [arg for root in roots for arg in ("--show", root)]
    done = subprocess.run([kit / "bin/antt-core", "--kernel", "new", "--allow-native-ext", "nat",
                           *show, path], text=True, capture_output=True, timeout=30)
    text = done.stdout + done.stderr
    if refuse:
        reason = re.search(rf'"?{roots[0]}"?: (?:[0-9]+:[0-9]+: )?(IndexMismatch|TypeMismatch):', text)
        common.need(done.returncode == 1 and reason and "passed" not in text.splitlines(), text[-1000:])
        print("refused", refuse, reason[1])
    else:
        common.need(done.returncode == 0 and done.stdout.splitlines()[-1:] == ["passed"]
                    and text.count("; axioms: none") == len(roots), text[-1000:])
        print("accepted without axioms", ", ".join(roots))


def check(kit, work):
    app, probe = build(kit, work)
    packets = [b"ABX", b"C", b"de", b"", b"tail"]
    trials = {
        "Clean": observe(app, probe, packets, 0, b"ABCde"),
        "Split": observe(app, probe, packets, 0, b"ABCde", cap=1),
        "Empty": observe(app, probe, [b"", b"tail"], 0, b""),
        "NoInput": observe(app, probe, [b"AB"], 1, b"AB"),
        "ReadOnly": observe(app, probe, [b"AB"], 2, b"", readonly=True),
        "Zero": observe(app, probe, [b"AB"], 2, b"", cap=0),
    }
    common.need(f"receiveError {errno.EAGAIN}" in trials["NoInput"][0]
                and f"writeError {errno.EBADF}" in trials["ReadOnly"][0]
                and "wrote 0" in trials["Zero"][0]
                and trials["Split"][0].count("wrote 1") == 5, "missing expected host reply")
    roots = ["safety", "prefixes", "drained", "unwritten"]
    source = MODEL
    for name, trial in trials.items():
        source += claim(name, trial)
        roots += [name, name + ".bytes"]
    kernel(kit, work, source, roots)

    def reject(label, trial, **change):
        kernel(kit, work, MODEL + claim("Control", trial, **change), ["Control"], label)

    split = trials["Split"]
    lines = split[0].copy()
    lines[lines.index("send 1 42")] = "send 1 41"
    reject("duplicate first byte on retry", split, lines=lines)
    reject("output after failed write", trials["ReadOnly"], output=b"A")
    reject("clean exit after failed receive", trials["NoInput"], lines=trials["NoInput"][0][:-1] + ["exit 0"])
    reject("exit before shutdown", trials["Clean"], lines=trials["Clean"][0][:-2] + ["exit 0"])
    # Change the transition relation itself. The unchanged induction must break.
    bad = MODEL.replace("(pending (one y)) (put b x)", "(pending (one x)) (put b x)")
    kernel(kit, work, bad, ["safety"], "short write retaining the wrong byte")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--kit", help="installed Apple Silicon kit prefix")
    args = parser.parse_args()
    try:
        with common.scratch() as folder:
            check(common.kit(args.kit).resolve(strict=True), folder)
    except (common.Failed, ValueError, OSError, subprocess.SubprocessError) as error:
        parser.exit(1, f"service: {error}\n")
