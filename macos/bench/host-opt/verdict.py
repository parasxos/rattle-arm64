#!/usr/bin/env python3
# SPDX-License-Identifier: Apache-2.0
"""Check one large generated program on each host with its own logic records."""
import argparse
from hashlib import sha256
import json
from pathlib import Path
import subprocess
import sys

MAC = Path(__file__).resolve().parents[2]
DELIVERY = MAC.parent / "community/mac-reproduction/0.4.2-delivery.json"
COUNT = 1024


def digest(path):
    return sha256(path.read_bytes()).hexdigest()


def source():
    # Keep every function on the path from main to the literal. Each promises 42.
    template = (MAC / "proofs/constant/main.rt").read_text()
    functions = []
    for i in range(COUNT):
        name = "main" if i == COUNT - 1 else f"step_{i}"
        function = template.replace("fn main()", f"fn {name}()")
        if i:
            function = function.replace("    42\n", f"    step_{i-1}()\n")
        functions.append(function)
    result = "\n".join(functions)
    if result.count("    42\n") != 1 or result.count("ensures") != COUNT:
        raise ValueError("unexpected constant template")
    return result


def release(kit):
    pins = json.loads(DELIVERY.read_bytes())
    for name in ("bin/rattle-host", "bin/antt-core", "bin/rattle-native", "share/rattle/host/rattle-mac-check"):
        if digest(kit / name) != pins["installed"][name]:
            raise ValueError(f"{name} differs from release")
    return kit / "bin/rattle-host"


def run(work, command):
    subprocess.run(command, cwd=work, stdin=subprocess.DEVNULL, check=True, timeout=1200)


def verify(kit, compiler, work):
    work.mkdir()
    share = kit / "share/rattle"
    (work / "kit").symlink_to(share, target_is_directory=True)
    (work / "main.rt").write_text(source())
    original = compiler == release(kit)
    args = ["--crate-name", "app", "--threads", "5" if original else "2", "--output"]
    opts = ["--logic-hashes", "kit/logic/hashes"]
    libraries = (share / "logic/hashes").read_text().splitlines()
    for line in libraries:
        name = line.split()[0]
        opts.extend(["--logic", f"{name}=kit/logic/{name}"])
    logic = [compiler, "logic", *args, "checked", "--library-crates", "core", *opts]
    if original:
        sys.path.insert(0, str(share / "host"))
        from proof_cache import Cache
        cache = Cache(work / "cache", compiler, share, work, reuse_only=True)
        cache.logic(logic, work / "checked", None)
    else:
        run(work, logic)
    opts += ["--checked-logic", "checked"]
    print("logic complete", len(libraries), flush=True)
    theorem = [compiler, "theorem", *args, "app.theorem", "main.rt", *opts, "--antt", "Lib.antt=kit/host/Lib.antt"]
    run(work, theorem)
    print("theorem passed", flush=True)
    for output, flag in (("app.mir", "--mir"), ("app.elf", "--baseline")):
        run(work, [compiler, "verdict", *args, output, *opts, flag, "app.theorem"])
        print(output, digest(work / output), flush=True)
    run(work, [kit / "bin/rattle-native", "--image", "app.elf", "-o", "app", "--checked"])
    result = subprocess.run([work / "app"], stdin=subprocess.DEVNULL, capture_output=True, timeout=15)
    if result.returncode != 42 or result.stdout or result.stderr:
        raise ValueError(f"unexpected checked program result: {result}")
    # One false contract as a control, using the same options and logic.
    sample = (MAC / "proofs/constant/main.rt").read_text().replace("    42\n", "    43\n")
    (work / "bad.rt").write_text(sample)
    rejected = subprocess.run(["bad.rt" if arg == "main.rt" else "bad.theorem" if arg == "app.theorem" else arg
                               for arg in theorem], cwd=work, capture_output=True, text=True, timeout=90)
    if (rejected.returncode != 1 or (work / "bad.theorem").exists()
            or "returns" not in rejected.stderr or "43" not in rejected.stderr):
        raise ValueError(f"expected a failed return clause: {rejected.stderr[-500:]}")
    print("refused 43 under the promise of 42", flush=True)
    observed = {name: digest(work / name) for name in ("main.rt", "app.mir", "app.elf", "app", "bad.rt")}
    observed.update(host=digest(compiler), exit=result.returncode, rejected_exit=rejected.returncode)
    (work / "checked.json").write_text(json.dumps(observed, indent=2) + "\n")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("kit", type=Path)
    parser.add_argument("compiler", type=Path)
    parser.add_argument("work", type=Path)
    a = parser.parse_args()
    verify(a.kit.resolve(strict=True), a.compiler.resolve(strict=True), a.work.resolve())
