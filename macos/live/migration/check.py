#!/usr/bin/env python3
# SPDX-License-Identifier: Apache-2.0
"""Replay the demo's actual session history and migration calls in AnTT."""
import argparse
from contextlib import closing
import json
import os
from pathlib import Path
import re
import shutil
import sqlite3
import subprocess
import sys
import tempfile
from unittest.mock import patch

HERE = Path(__file__).resolve().parent
MAC = HERE.parents[1]
sys.path[:0] = [str(HERE.parent), str(MAC / "proofs")]
import entry
from install import native, rejected

ROOT = "Rattle-migration-specs.Counter."
OBS = "Rattle-migration-specs.Observed."
TRIAL = "Counter.trial"


def number(value):
    if type(value) is not int or not 0 <= value < 2**64:
        raise ValueError(f"invalid u64: {value!r}")
    return str(value)


def state(value):
    if isinstance(value, list):
        item, = value
        return f"singleton {number(item)}"
    return f"scalar {number(value)}"


def event(row):
    session = {"busy": "busy", "idle": "idle"}
    name = session[row["session"]]
    version = number(row["version"])
    kind = row["event"]
    if kind == "applied":
        return f"applied {name} {version}"
    if kind == "forked":
        return f'forked {name} {version} {session[row["target"]]} {number(row["target_version"])}'
    if kind in ("activated", "undone"):
        previous = row["previous"]
        return f"{kind} {name} {0 if previous is None else number(previous)} {version}"
    raise ValueError(f"unsupported event {kind}")


def operations(name):
    """Project only the demo's two output expressions, assuming a decoded u64."""
    source = (MAC / "keyed/demo" / (name + ".rt")).read_text()
    add, migrate = re.findall(r'^        println!\((.*)\);$', source, re.M)
    if source.count("println!") != 2 or not (source.index('if action == "add"') <
            source.index(add) < source.index('if action == "migrate"') < source.index(migrate)):
        raise ValueError("unexpected counter branches")
    fmt, amount = add.split(", count + ")
    shape = {'"{}"': "scalar", '"[{}]"': "singleton"}[fmt]
    output = {'"{count}"': "scalar", '"[{count}]"': "singleton"}[migrate]
    return (f"abbrev pub {name}_add : State → State\n"
            f"{name}_add s = {shape} (count s + {number(int(amount))})\n"
            f"abbrev pub {name}_migrate : State → State\n"
            f"{name}_migrate s = {output} (count s)\n")


def observe(kit):
    os.environ["RATTLE_LIVE_NATIVE"] = str(kit)
    from test_migration import Migration, live

    class Probe(Migration):
        def setUp(self):
            super().setUp()
            self.samples = []
            self.calls = []

        def states(self):
            values = super().states()
            self.samples.extend(values)
            return values

        def tearDown(self):
            # Read both sessions in commit order, after the resumed request.
            with closing(sqlite3.connect(self.database)) as db:
                self.history = [json.loads(row[0]) for row in
                                db.execute("SELECT record FROM history ORDER BY id")]
            super().tearDown()

        def transition(self, code, before, words, *args):
            # The batch changes run here. CLI requests run in separate processes.
            self.assertEqual(words, ["migrate"])
            program, = [name for name in ("first", "second")
                        if code == (self.work / name).read_bytes()]
            after = transition(code, before, words, *args)
            self.calls.append((program, json.loads(before), json.loads(after)))
            return after

    probe = Probe("test_request_in_flight")
    transition = live.transition
    with patch.object(live, "transition", probe.transition):
        probe.debug()
    return probe.history, probe.calls, probe.samples


def recording(folder, history, calls, samples):
    log = list(map(event, history))
    states = list(map(state, samples))
    inputs = [f"{app} ({state(before)}) ({state(after)})" for app, before, after in calls]
    print("Journal", log, "calls", inputs, "states", samples, flush=True)
    # Mutate only the recorded evidence. Keep the programs and proof unchanged.
    fork, = [i for i, row in enumerate(history) if row["event"] == "forked"]
    duplicate = log[:fork + 2] + log[fork + 1:]
    stale = inputs.copy()
    stale[2] = f"first ({state(calls[0][2])}) ({state(calls[0][1])})"
    lost = states.copy()
    lost[6] = state(calls[0][1])
    with (folder / "Observed.antt").open("w") as out:
        print("from Prim.Native.Nat use ℕ, ◌+◌\nfrom std.List use List, [], ◌∷◌", file=out)
        print("from Rattle.migration.specs.Schema use State, scalar, singleton, count, Event,"
              " applied, activated, undone, forked, busy, idle, Call, first, second", file=out)
        print(operations("first"), operations("second"), sep="", file=out)
        print(f"abbrev pub start : ℕ\nstart = {number(samples[0])}", file=out)
        for key, typ, terms in (("journal", "Event", log), ("duplicate", "Event", duplicate),
                                ("calls", "Call", inputs), ("stale", "Call", stale),
                                ("states", "State", states), ("lost", "State", lost)):
            print(f"abbrev pub {key} : List {typ}\n{key} = [ {', '.join(terms)} ]", file=out)


def verify(kit, work, values):
    checker = kit / "bin/antt-core"
    native(checker)
    folder = work / "specs"
    folder.mkdir()
    for path in HERE.glob("*.antt"):
        shutil.copyfile(path, folder / path.name)
    recording(folder, *values)
    subprocess.run([sys.executable, "-B", MAC.parent / "arm64-evidence/wc/macho/check_antt.py",
                    "--kit", kit, "--keep", f"migration={folder}"],
                   env={**os.environ, "TMPDIR": str(work)}, check=True)
    out, = work.glob("check_antt.*/out")
    entry.modules(out, work / "modules", [ROOT + "observed"])
    trial = work / "counter.core.antt"
    for label, inputs in (("journal", "journal calls states"), ("duplicate", "duplicate calls states"),
                          ("stale inverse", "journal stale states"), ("lost edit", "journal calls lost")):
        terms = " ".join(f'"{OBS}{key}"' for key in inputs.split())
        goal = f'"{TRIAL}" : "{ROOT}Trace" {terms}'
        trial.write_text(f'{goal}\n"{TRIAL}" = "{ROOT}observed"\n')
        show = ["--show", ROOT + "preserves"] if label == "journal" else []
        run = subprocess.run([checker, "--kernel", "new", "--allow-native-ext", "nat,char,string",
                              "-j", "3", *show, "--show", TRIAL, "modules", trial.name],
                             cwd=work, capture_output=True, text=True)
        if label == "journal":
            lines = run.stdout.splitlines()
            proof = f'"{ROOT}preserves" : "{ROOT}Preserves"'
            if (run.returncode or not lines or lines[-1] != "passed" or
                    not all(item in lines and lines[lines.index(item) + 1].endswith("; axioms: none")
                            for item in (proof, goal))):
                raise ValueError(f"journal proof failed\n{run.stdout[-600:]}\n{run.stderr[-600:]}")
            i = lines.index(proof)
            print("\n".join(lines[:2] + lines[i:i+2] + lines[-3:]))
        else:
            print("Refused", label, rejected(run.returncode, run.stdout + run.stderr, TRIAL))


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("kit", type=Path)
    kit = cli.parse_args().kit.resolve(strict=True)
    with tempfile.TemporaryDirectory() as work:
        verify(kit, Path(work).resolve(), observe(kit))
