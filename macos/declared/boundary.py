# SPDX-License-Identifier: Apache-2.0
"""Check a linked declared_both call against the 0.4.2 verdict's exact axiom."""
import os
from pathlib import Path
import shutil
import subprocess
import sys

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent / "proofs"))
import entry
import runtime
from install import digest, native, rejected
import words
from barriers import target
from common import need, run

ROOT = "Rattle-linked-specs.Boundary."
CLAUSE = """axiom app::declared_both, of the symbol `declared_both`
    // Its type is `fn(bool, bool) -> bool`.
    // A clause can assume more than it reads. See "With foreign code" in docs/THREAT_MODEL.md.
    pub safe fn declared_both(left: bool, right: bool) -> bool
        ensures { result ≡ (left && right) };"""


def extract(program, places, adapter, work):
    """The symbols are read independently of the direct branches in the file."""
    symbols = [parts for row in run("nm", "-n", program).splitlines() if len(parts := row.split()) == 3]

    def symbol(kind, name):
        at, = [int(value, 16) for value, ty, label in symbols if ty == kind and label == name]
        return at

    def block(start, count):
        return [places[start + 4 * i] for i in range(count)]

    provider = symbol("T", "_declared_both")
    other = symbol("T", "_declared_eight")
    key = symbol("S", "_rat_key_offset")
    caller, = [at for at, word in places.items() if word >> 26 == 0x25 and target(word, at) == adapter]
    stub = target(places[adapter + 100], adapter + 100)
    gate = target(places[stub], stub)
    site = gate + 40
    need(provider != other and places[site] >> 26 == 0x25 and target(places[site], site) == provider,
         "unexpected C symbol")
    # Change only the final BL. The signed copy is inspected, never executed.
    distance = other - site
    need(distance % 4 == 0 and -(1 << 27) <= distance < 1 << 27, "alternative symbol out of range")
    changed = words.edited(program, work / "wrong-symbol", site, 0x94000000 | ((distance // 4) & 0x3ffffff))
    copy, _ = words.barriers.words(changed)
    need(target(copy[site], site) == other, "failed to substitute the other symbol")
    return dict(caller=caller, call=places[caller], adapter=adapter, body=block(adapter, 31),
                stub=stub, jump=places[stub], gate=gate, switch=block(gate, 10), branch=places[site],
                resume=block(site + 4, 4), provider=provider, code=block(provider, 2), key=key,
                changed=copy[site], other=other)


def elaborate(kit, work, fields):
    specs = work / "linked"
    specs.mkdir()
    runtime.module(specs, fields)
    shutil.copyfile(HERE / "Boundary.antt", specs / "Boundary.antt")
    command = [sys.executable, "-IB", HERE.parents[1] / "arm64-evidence/wc/macho/check_antt.py",
               "--kit", kit, "--keep", f"linked={specs}"]
    for name, folder in runtime.processor(work):
        command += ["--on", f"{name}={folder}", "--rename", f"{name}={name}"]
    subprocess.run(command, env={**os.environ, "TMPDIR": str(work)}, check=True)
    out, = work.glob("check_antt.*/out")
    return out


def replay(kit, work, fields, out):
    roots = [ROOT + name for name in ("missing", "effect", "linked", "refused")]
    entry.modules(out, work / "modules", roots)
    checker = kit / "bin/antt-core"
    native(checker)
    print("antt-core SHA256", digest(checker))
    trial = work / "trial.core.antt"
    for key in ("branch", "changed"):
        claim = f'"Boundary.trial" : "{ROOT}Contract" (\\nat {fields[key]})'
        trial.write_text(f'{claim}\n"Boundary.trial" = "{ROOT}linked"\n')
        names = [*roots, "Boundary.trial"]
        show = [arg for name in names for arg in ("--show", name)]
        done = subprocess.run([checker, "--kernel", "new", "--allow-native-ext", "nat,char,string",
                               "-j", "2", *show, "modules", trial.name], cwd=work, capture_output=True, text=True)
        if key == "branch":
            lines = done.stdout.splitlines()
            need(done.returncode == 0 and lines[-1:] == ["passed"] and lines[-3] == claim
                 and sum(line.endswith("; axioms: none") for line in lines) == len(names),
                 f"linked proof failed: {done.stdout[-500:]} {done.stderr[-700:]}")
            print(*names, "checked without axioms")
        else:
            why = rejected(done.returncode, done.stdout + done.stderr, "Boundary.trial")
            print(f"control: BL to _declared_eight refused at Boundary.trial ({why})")


def check(kit, work, program, axioms, places, adapter):
    need(axioms.count(CLAUSE) == 1, "expected declared_both with its exact Boolean contract")
    run("/usr/bin/codesign", "--verify", "--strict", program)
    before = digest(program)
    print("linked Mach-O SHA256", before)
    folder = work / "boundary"
    folder.mkdir()
    fields = extract(program, places, adapter, folder)
    replay(kit, folder, fields, elaborate(kit, folder, fields))
    need(digest(program) == before, "linked file changed during checking")
