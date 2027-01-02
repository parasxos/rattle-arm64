"""Compile the compiler with one of the two that hosts.py built.

The target is `compiler/cli/rattle`, the whole command with its optimizer and prover, or
`compiler/cli/bootstrap`, which has only the steps that compile. Both are built with baseline
objects. The whole command is linked as full.py says.
"""
import concurrent.futures
import hashlib
from pathlib import Path
import shutil
import subprocess
import sys

import hosts
import lower

FULL, BOOTSTRAP = "compiler/cli/rattle", "compiler/cli/bootstrap"
TARGETS = (FULL, BOOTSTRAP)
HERE = Path(__file__).resolve().parent
LIBRARIES = ",".join(lower.cross.LIBRARY)
LINK = lower.ROOT / "rattle/compiler/backend/aarch64/macos/link.sh"
KINDS = ("interface", "codegen-interface", "object")


def sources(gen, work):
    """A copy of the compiler's sources, and its crates in dependency order. Paths are relative to
    `work`, since the files record them."""
    tree = lower.ROOT / "rattle"
    work.mkdir(parents=True)
    for part in ("compiler", "library", "third_party"):
        shutil.copytree(tree / part, work / part, symlinks=True)
    shutil.copytree(gen / "build", work / "build")
    units = lower.units_of("compiler/cli/bootstrap", generated=gen)
    return [(u["name"], u["source"], u["deps"]) for u in units]


def steps(compiler, work, name, root, deps):
    """The three steps that compile one crate into `work`/out."""
    below = [w for d in deps for w in ("--interface", f"out/{d}.interface",
                                       "--codegen-interface", f"out/{d}.codegen-interface")]
    for kind in KINDS:
        options = ["--baseline"] if kind == "object" else []
        done = subprocess.run([compiler, kind, "--library-crates", LIBRARIES, "--crate-name", name,
                               "--output", f"out/{name}.{kind}", *options, *below, root],
                              cwd=work, capture_output=True, text=True)
        if done.returncode:
            raise RuntimeError(f"{name} {kind}: exit {done.returncode}: {done.stderr}")


def crates(compiler, work, units, jobs):
    """Every crate, each after its dependencies, at most `jobs` at once."""
    (work / "out").mkdir()
    done, waiting, running = set(), list(units), {}
    with concurrent.futures.ThreadPoolExecutor(jobs) as pool:
        while waiting or running:
            for unit in [u for u in waiting if done.issuperset(u[2])]:
                waiting.remove(unit)
                running[pool.submit(steps, compiler, work, *unit)] = unit[0]
            finished, _ = concurrent.futures.wait(running, return_when=concurrent.futures.FIRST_COMPLETED)
            for future in finished:
                future.result()
                done.add(running.pop(future))
                hosts.log(f"{len(done)}/{len(units)} crates")


def link(compiler, work, crate, objects, output):
    """Link objects into a Mac executable, `output`. Gives the compiler's refusal, if there is one."""
    image = f"{output}.s"
    done = subprocess.run([compiler, "link", "--library-crates", LIBRARIES, "--crate-name", crate,
                           "--output", image, "--unproved", "--target", "aarch64-macos", *objects],
                          cwd=work, capture_output=True, text=True)
    if done.returncode:
        return done.stderr
    subprocess.run(["/bin/sh", LINK, image, output], cwd=work, check=True, stdin=subprocess.DEVNULL)
    return None


def full(*words):
    subprocess.run([sys.executable, "-B", HERE / "full.py", *words], check=True)


def build(compiler, work, target, *, gen=None, bundle=None, bridge=None, pinned=None):
    """The compiler, compiled by `compiler`: `work`/out/rattle and everything on the way to it.

    The bootstrap compiler takes `gen`, the generated sources of hosts.py. The whole command takes
    `bundle`, the three generated crates, and `pinned`, the folder of the parts that Apple's tools
    link, which is made from `bridge` if it doesn't exist. Gives the crates of the bootstrap
    compiler, which is all that the other steps need.
    """
    if target == BOOTSTRAP:
        units = sources(gen, work)
        crates(compiler, work, units, 2)
        refusal = link(compiler, work, "bootstrap", [f"out/{u[0]}.object" for u in units], "out/rattle")
        if refusal:
            raise RuntimeError(f"link: {refusal}")
        return units
    work.mkdir(parents=True)
    full("sources", bundle, work / "sources")
    full("objects", compiler, work / "sources", work / "gen")
    if not pinned.exists():
        full("pin", work / "gen", bridge, pinned)
    full("link", compiler, work / "gen", pinned, work / "out")
    return None


def again(compiler, gen, tree, objects, name, whole):
    """Compile one crate of a finished build once more, over its files in `objects`."""
    target = FULL if whole else BOOTSTRAP
    units = lower.capture.plan(lower.ROOT / "rattle", target)
    unit = next(u for u in units if u["name"] == name)
    below = [w for d in unit["deps"] for w in ("--interface", objects / f"{d}.interface",
                                               "--codegen-interface", objects / f"{d}.codegen-interface")]
    for kind in KINDS:
        subprocess.run([compiler, kind, "--library-crates", LIBRARIES, "--crate-name", name,
                        "--output", objects / f"{name}.{kind}",
                        *(["--baseline"] if kind == "object" else []), *below, unit["source"]],
                       cwd=tree, check=True)


def manifest(work, *folders):
    """The SHA-256 of every file below `folders` of `work`."""
    return {str(p.relative_to(work)): hashlib.sha256(p.read_bytes()).hexdigest()
            for f in folders for p in sorted((work / f).rglob("*")) if p.is_file() and not p.is_symlink()}


def parts(target):
    """The folders of a build that hold what the compiler and the linker wrote."""
    return ("gen/objects", "out") if target == FULL else ("out",)
