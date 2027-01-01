#!/usr/bin/env python3
# SPDX-License-Identifier: Apache-2.0
"""Build the example and its bad control, or test a trusted wheel on a second Mac."""
import argparse
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile

HERE = Path(__file__).resolve().parent
PROJECT = HERE.parent / "library/checked"

# Run inside an isolated interpreter with no checkout or bridge on its search path.
PROBE = """
import ast, hashlib, json, shutil, sys
from pathlib import Path
sys.path.insert(0, sys.argv[1])
import admission
folder = Path(admission.__file__).parent
assert folder.parent == Path(sys.argv[1])
assert shutil.which('rattle-mac') is None
assert (folder / 'py.typed').is_file()
stub = (folder / '__init__.pyi').read_text()
ast.parse(stub)
assert 'def decide(' in stub and '-> int:' in stub
scope = json.loads((folder / 'proof-scope.json').read_text())
assert not scope['native_library_proved']
assert 'policy.mir' in scope['mir_sha256']
assert scope['library_sha256'] == hashlib.sha256((folder / 'libadmission.dylib').read_bytes()).hexdigest()
answers = [admission.decide(*a) for a in ((3,7,10,5), (6,0,10,5), (4,7,10,5))]
assert answers == [0, 1, 2], answers
print('Admitted, over limit, no space:', answers)
"""


def consume(wheel, work):
    target = work / "installed"
    subprocess.run([sys.executable, "-Im", "pip", "install", "--no-index", "--no-deps",
                    "--target", target, wheel.resolve(strict=True)], cwd=work, check=True)
    subprocess.run([sys.executable, "-IB", "-c", PROBE, target], cwd=work, check=True,
                   env={"PATH": "/usr/bin:/bin", "HOME": str(work)})


def build(work):
    sys.path.insert(0, str(HERE))
    import library_wheel
    # shapes.rt includes a positional argument named "from" in Rattle.
    _, records, functions, _, _ = library_wheel.package.api([HERE.parent / "library/python/shapes.rt"])
    stubs = library_wheel.stub(dict(records=records, functions=functions))
    if "class Point(" not in stubs or "def copied(" not in stubs:
        raise ValueError("the bridge lost the record or slice stub")

    cmd = [sys.executable, "-IB", HERE / "library_wheel.py", "--name", "admission"]
    subprocess.run([*cmd, PROJECT / "policy.crates", "-o", work / "dist"], check=True)
    wheel, = (work / "dist").glob("*.whl")
    bad = work / "changed"
    shutil.copytree(PROJECT, bad)
    source = bad / "policy.rt"
    text = source.read_text()
    clause = "specs.Means size used capacity limit result"
    if text.count(clause) != 1:
        raise ValueError("the policy fixture changed")
    source.write_text(text.replace(clause, "result ≡ 8"))
    failed = subprocess.run([*cmd, bad / "policy.crates", "-o", work / "rejected"],
                            capture_output=True, text=True)
    if (failed.returncode != 1 or "goal returns" not in failed.stderr or
            "result ≡ 8" not in failed.stderr or (work / "rejected").exists()):
        raise ValueError("expected the false postcondition to block packaging\n" + failed.stderr)
    print("The changed contract failed and produced no wheel.")
    return wheel


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    mode = cli.add_mutually_exclusive_group()
    mode.add_argument("--export", type=Path, help="stage the checked wheel and this consumer in a new directory")
    mode.add_argument("--consumer", type=Path, help="test an existing admission wheel without a compiler")
    args = cli.parse_args()
    with tempfile.TemporaryDirectory() as tmp:
        folder = Path(tmp).resolve()
        wheel = args.consumer or build(folder)
        if args.export:
            args.export.mkdir()
            shutil.copyfile(wheel, args.export / wheel.name)
            shutil.copyfile(__file__, args.export / Path(__file__).name)
        else:
            consume(wheel, folder)
