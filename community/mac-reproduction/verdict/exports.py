#!/usr/bin/env python3
# SPDX-License-Identifier: Apache-2.0
"""Check selected Mac compiler exports with the released compiler and a gen2 rebuild."""
import argparse
from hashlib import sha256
import json
import os
from pathlib import Path
import platform
import re
import resource
import shutil
import subprocess
import sys

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import compare as graph
from check import COMMIT, require

# The installed logic supplies the first 42 libraries. Use the ARM64 copies
# of Function and Tables. The writer needs the compiler's complete lemma set.
EXTRA = {
    "Behavior": "backend/refinement/behavior",
    "Instances": "backend/refinement/instances",
    "Function": "backend/aarch64/proofs/refinement/function",
    "Usable": "backend/abi/layout/usable",
    "Tables": "backend/aarch64/proofs/abi/tables/model",
    "Lists": "base/lists",
    "Lemmas": "lemmas",
}
TARGETS = ("macho_writer", "admission", "adapters", "mac_adapters", "hosted")


def inputs(kit, out):
    require((platform.system(), platform.machine()) == ("Darwin", "arm64"), "Use Apple Silicon")
    delivery = json.loads((HERE.parent / "0.4.2-delivery.json").read_bytes())
    for name, digest in delivery["installed"].items():
        require(graph.digest(kit / name) == digest, "Different installed file: " + name)
    require((kit / "share/rattle/proofs.sha256").read_text().split()[0] ==
            delivery["resources"]["rattle-proofs-0.4.2.tar.xz"], "Different proof archive")
    path = out / "gen2/generation.json"
    data = graph.receipt(path)
    subprocess.run([sys.executable, "-IB", HERE / "compare.py", path], check=True)
    src = out / "src"
    git = ["git", "-C", src]
    require(subprocess.check_output([*git, "rev-parse", "HEAD"]).decode().strip() == COMMIT,
            "Expected the release checkout")
    require(not subprocess.check_output([*git, "status", "--porcelain", "--untracked-files=all",
                                        "--ignored", "--", "rattle/compiler"]),
            "Use a clean release compiler tree")
    graph.mac(src / "rattle", data)
    return {u["name"]: u for u in data["units"]}


def logic(compiler):
    base = Path("kit/logic")
    pins = (base / "hashes").read_text()
    options = ["--logic-hashes", "hashes"]
    for line in pins.splitlines():
        name = line.split()[0]
        options += ["--logic", f"{name}={base / name}"]
    for key, source in EXTRA.items():
        dest = Path("Rattle" + key)
        shutil.copytree(compiler / source / "src", dest)
        paths = sorted(p.relative_to(dest).as_posix() for p in dest.rglob("*.antt"))
        data = b"".join((dest / p).read_bytes() + b"\0" for p in paths)
        digest = sha256(len(data).to_bytes(8, "little") + data).hexdigest()
        pins += " ".join([dest.name, digest, *paths]) + "\n"
        options += ["--logic", f"{dest}={dest}"]
    Path("hashes").write_text(pins)
    return options


def measure(command, name):
    print(name, flush=True)
    log = Path(name + ".log")
    with log.open("wb") as stream:
        result = subprocess.run(["/usr/bin/time", "-l", *command], stdin=subprocess.DEVNULL,
                                stdout=stream, stderr=subprocess.STDOUT)
    if result.returncode:
        sys.exit(log.read_text(errors="replace")[-1800:])
    require(Path(name).exists(), "Missing output " + name)


def check_crates(build, proof, units, out, work):
    libs = [(n, build.LIBRARY / n / "src/lib.rt", deps) for n, deps in build.cross.LIBRARY.items()]
    os.environ["RATTLE_PROOF_CACHE"] = str(work / "cache")
    import proof_cache
    proof.verify(build.COMPILER, build.SHARE, libs, work, library=True, projects={},
                 reuse_only=True, cache=proof_cache.directory(), jobs=1)
    tree = out / "src/rattle"
    flags = logic(tree / "compiler")

    def step(action, crate, *args):
        dest = "extra" if action == "logic" else crate + "." + action
        measure([build.COMPILER, action, "--crate-name", crate, "--threads", "2",
                 "--output", dest, "--library-crates", ",".join(build.cross.LIBRARY), *args], dest)

    step("logic", "macho_writer", *flags)
    flags += ["--checked-logic", "extra"]
    checked = set(build.cross.LIBRARY)

    def visit(name):
        if name in checked:
            return
        unit = units[name]
        for dep in unit["deps"]:
            visit(dep)
        source = tree / unit["source"]
        specs, proofs = proof.proof_files(source.parent.parent)
        if name == "object":
            # Same two layers, in order, as aarch64/proofs/object_specs.
            overrides, _ = proof.proof_files(tree / "compiler/backend/aarch64/proofs/object")
            specs.update(overrides)
        below = set(unit["deps"])
        for dep in reversed(units):
            if dep in below:
                below.update(units[dep]["deps"])
        # For the writer, load the complete standard library in library order.
        # Its gen2 direct dependencies are core and std. Check both resulting
        # interfaces byte for byte against the actual Mac generation below.
        names = build.cross.LIBRARY if name == "macho_writer" else unit["deps"]
        faces = [arg for dep in names for arg in
                 ("--interface", dep + ".interface", "--codegen-interface", dep + ".rtc")]
        step("interface", name, source, *faces, "--codegen-output", name + ".rtc")
        for suffix, kind in ((".interface", ".interface"), (".rtc", ".codegen-interface")):
            require(Path(name + suffix).read_bytes() == (out / "gen2/objects" / (name + kind)).read_bytes(),
                    "Different gen2 interface: " + name + kind)
        lower = [arg for dep in units if dep in below for arg in ("--contracts", dep + ".contracts")]
        step("contracts", name, source, *faces, *flags, *lower, *proof.antt("--antt", specs))
        if name in TARGETS:
            own = ["--contracts", name + ".contracts"]
            step("theorem", name, source, *faces, *flags, *lower, *own, *proof.antt("--antt", proofs))
            step("typing", name, name + ".theorem", *flags, *lower, *own)
        checked.add(name)

    # First build the small subset also needed for the AArch64 linker.
    for name in ("macho_writer", "std_lemmas", "goal_lemmas", "limits", "machine_constants",
                 "pool", "base", "encoding", "object", "a64_assembler", *TARGETS):
        visit(name)
    return sorted(checked.difference(build.cross.LIBRARY))


def replay(kit):
    """Ask the standalone kernel about the release's own Mach-O example and a wrong byte."""
    prefix = "Rattle-macho_writer-specs."
    case = prefix + "MacFileCases"
    files = {f.stem: f for base in ("extra", "macho_writer.contracts.cache")
             for f in Path(base).glob("*.oantt")}
    modules = Path("example")
    modules.mkdir()
    todo = {case}
    while todo:
        path = files[todo.pop()]
        if (modules / path.name).exists():
            continue
        shutil.copyfile(path, modules / path.name)
        with path.open("rb") as stream:
            for line in stream:
                if line.startswith(b"--@ interface "):
                    break
                if line.startswith((b"--@ import ", b"--@ saw ")):
                    todo.add(line.split()[2].decode())
    names = ["Writer.trial", case + ".holds_of", case + ".changed_refused", case + ".left_out_refused"]
    cmd = [kit / "bin/antt-core", "--kernel", "new", "--allow-native-ext", "nat,char,string", "-j", "2"]
    for byte in (0, 1):
        term = Path(f"byte{byte}.core.antt")
        term.write_text(f'"Writer.trial" : "{prefix}MacFile.IsMacFile" '
                        f'("{case}.mac" (\\nat {byte})) "{case}.image"\n'
                        f'"Writer.trial" = "{case}.holds_of"\n')
        p = subprocess.run([*cmd, *[x for n in names for x in ("--show", n)], modules, term],
                           text=True, capture_output=True)
        text = p.stdout + p.stderr
        Path(f"byte{byte}.log").write_text(text)
        if byte == 0:
            require(p.returncode == 0 and p.stdout.rstrip().endswith("\npassed")
                    and sum(line.endswith("; axioms: none") for line in p.stdout.splitlines()) == len(names),
                    "Expected the original terms without axioms. See byte0.log")
        else:
            require(p.returncode == 1 and "passed" not in text.splitlines()
                    and re.search(r'"Writer\.trial": (?:\d+:\d+: )?TypeMismatch:', text),
                    "Expected a type mismatch for the changed byte. See byte1.log")
    return {"modules": len(list(modules.glob("*.oantt"))), "accepted_without_axioms": names,
            "changed_second_word": "Writer.trial refused with TypeMismatch", "kernel": "new",
            "native_extensions": ["nat", "char", "string"]}


def result(kit, proof, checked):
    def limit(kind):
        soft, _ = resource.getrlimit(kind)
        return "unlimited" if soft == resource.RLIM_INFINITY else soft

    def usage(name):
        text = Path(name + ".log").read_text()
        return int(re.search(r"(\d+)\s+maximum resident set size", text).group(1))

    terms = {}
    for name in TARGETS:
        module = "Rattle-" + name + "-crate-theorems"
        for path in sorted(Path(name + ".theorem.cache").glob(module + "*.oantt")):
            with path.open("rb") as stream:
                api = json.loads(next(line[14:] for line in stream if line.startswith(b"--@ interface ")))
            terms[path.stem] = sorted(t["spelling"] for t in api["exports"])
        found = {item for key in terms if key.startswith(module) for item in terms[key]}
        wanted = {"macho_writer": {"accepts", "executable"}, "admission": {"admit", "binding-check"},
                  "adapters": {"add_darwin"}, "mac_adapters": {"add"}, "hosted": {"routines-named_stubs"}}
        require(wanted[name] <= found, "Missing theorem exports for " + name)
    rows = ["extra"] + [name + "." + step for name in checked for step in ("interface", "contracts")]
    rows += [name + "." + step for name in TARGETS for step in ("theorem", "typing")]
    installed = [kit / "bin" / n for n in ("rattle-host", "antt-core")]
    return {
        "source": COMMIT, "generation": graph.RECEIPT, "macos": platform.mac_ver()[0],
        "hardware": subprocess.check_output(["sysctl", "-n", "machdep.cpu.brand_string"], text=True).strip(),
        "tools": {p.name: graph.digest(p) for p in installed},
        "logic_manifest": graph.digest(Path("hashes")),
        "borrowed": {"installed_library": list(proof.cross.LIBRARY),
                     "omissions": proof.OMITTED,
                     "proof_package": Path("kit/proofs.sha256").read_text().split()[0]},
        "matching_interface_pairs": checked,
        "fresh_contracts": checked, "fresh_theorem_and_typing": TARGETS,
        "theorem_module_exports": terms,
        "compiler_verdict": False, "native_example": replay(kit),
        "compiler_threads_per_step": 2, "address_limit_bytes": limit(resource.RLIMIT_AS),
        "stack_limit_bytes": limit(resource.RLIMIT_STACK),
        "peak_resident_bytes_by_step": {name: usage(name) for name in rows},
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    for arg in ("kit", "rebuild", "work"):
        parser.add_argument("--" + arg, type=Path, required=True)
    args = parser.parse_args()
    kit, out = (p.resolve(strict=True) for p in (args.kit, args.rebuild))
    work = args.work.resolve()
    work.mkdir(parents=True, exist_ok=True)
    require(not any(work.iterdir()), "Use an empty work directory")
    units = inputs(kit, out)
    sys.path.insert(0, str(kit / "share/rattle/host"))
    import build
    import proof
    os.chdir(work)
    checked = check_crates(build, proof, units, out, work)
    report = result(kit, proof, checked)
    Path("exports.json").write_text(json.dumps(report, indent=2) + "\n")
    print("Selected Mac exports and byte control passed. Report in", work / "exports.json")


if __name__ == "__main__":
    main()
