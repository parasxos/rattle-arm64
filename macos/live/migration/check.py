#!/usr/bin/env python3
# SPDX-License-Identifier: Apache-2.0
"""Match one real two-session journal to an AnTT rollback theorem."""
import argparse
from contextlib import closing
import json
import os
from pathlib import Path
import sqlite3
import subprocess
import sys
import tempfile

HERE = Path(__file__).resolve().parent
MAC = HERE.parents[1]
sys.path[:0] = [str(HERE.parent), str(MAC / "proofs")]
import entry
from install import native, rejected

ROOT = "Rattle-migration-specs.Counter."
TRIAL = "Counter.trial"


def observe(kit):
    os.environ["RATTLE_LIVE_NATIVE"] = str(kit)
    from test_migration import Migration

    class Probe(Migration):
        def setUp(self):
            super().setUp()
            self.samples = []

        def states(self):
            values = super().states()
            if len(self.samples) == 1:
                # The earlier row is still present until the owner undoes the swap.
                with closing(sqlite3.connect(self.database)) as db:
                    old, new = db.execute("SELECT state FROM versions WHERE session='busy' ORDER BY id")
                self.held = json.loads(old[0])
                self.assertEqual(json.loads(new[0]), values[0])
            self.samples.append(values)
            return values

        def traces(self):
            busy, idle = super().traces()
            self.events = [e["event"] for e in busy]
            return busy, idle

    probe = Probe("test_request_in_flight")
    probe.debug()
    start, migrated, changed, undone, resumed = probe.samples
    events = probe.events
    completions = events[events.index("forked") + 1:events.index("activated", events.index("forked"))]
    print("Observed", probe.samples, "after request", probe.held, "journal", events)
    return [start[0], probe.held, migrated[0][0], changed[0][0], undone[0], resumed[0],
            resumed[1], completions.count("applied")]


def verify(kit, work, values):
    checker = kit / "bin/antt-core"
    native(checker)
    subprocess.run([sys.executable, "-B", MAC.parent / "arm64-evidence/wc/macho/check_antt.py",
                    "--kit", kit, "--keep", f"migration={HERE}"],
                   env={**os.environ, "TMPDIR": str(work)}, check=True)
    out, = work.glob("check_antt.*/out")
    entry.modules(out, work / "modules", [ROOT + "observed"])
    trial = work / "counter.core.antt"
    for label, inputs in (("journal", values), ("duplicate", [*values[:-1], 2]),
                          ("lost edit", [*values[:4], values[1], *values[5:]])):
        if any(type(n) is not int or not 0 <= n < 2**64 for n in inputs):
            raise ValueError("invalid u64 state")
        terms = " ".join(f"(\\nat {n})" for n in inputs)
        goal = f'"{TRIAL}" : "{ROOT}Trace" {terms}'
        trial.write_text(f'{goal}\n"{TRIAL}" = "{ROOT}observed"\n')
        run = subprocess.run([checker, "--kernel", "new", "--allow-native-ext", "nat,char,string",
                              "-j", "3", "--show", TRIAL, "modules", trial.name],
                             cwd=work, capture_output=True, text=True)
        if label == "journal":
            lines = run.stdout.splitlines()
            if (run.returncode or len(lines) < 3 or lines[-1] != "passed" or
                    lines[-3] != goal or not lines[-2].endswith("; axioms: none")):
                raise ValueError(f"journal proof failed\n{run.stdout[-600:]}\n{run.stderr[-600:]}")
            print("\n".join(lines[:2] + lines[-3:]))
        else:
            print("Refused", label, rejected(run.returncode, run.stdout + run.stderr, TRIAL))


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("kit", type=Path)
    kit = cli.parse_args().kit.resolve(strict=True)
    with tempfile.TemporaryDirectory() as work:
        verify(kit, Path(work).resolve(), observe(kit))
