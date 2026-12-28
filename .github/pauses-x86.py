import json, pathlib, subprocess, sys
sys.path[:0] = ["macos", "macos/pauses"]
import cross, live, measure
compiler, library, work = (pathlib.Path(it).absolute() for it in sys.argv[1:])
compiler.chmod(0o755)
work.mkdir()
LIBS = ",".join(cross.LIBRARY)
def compile(crate, path, deps, out):
    for kind in ("interface", "codegen-interface", "object"):
        command = [compiler, kind, "--library-crates", LIBS, "--crate-name", crate, "--output", out / f"{crate}.{kind}"]
        if kind == "object":
            command.append("--baseline")
        for dep in deps:
            command += ["--interface", work / f"{dep}.interface", "--codegen-interface", work / f"{dep}.codegen-interface"]
        done = subprocess.run([str(it) for it in [*command, path]], stdin=subprocess.DEVNULL, capture_output=True, text=True)
        print(crate, kind, done.returncode, done.stderr[:9000], flush=True)
        if done.returncode:
            sys.exit(1)
for n, d in cross.LIBRARY.items():
    compile(n, library / n / "src/lib.rt", d, work)
rust = work / "rust"; rust.mkdir()
rusts = measure.build(rust, None)
rattles = []
for name, on in (("first", "false"), ("second", "true")):
    out = work / name; out.mkdir()
    source = out / "orders.rt"
    source.write_text(pathlib.Path("macos/pauses/orders.rt").read_text().replace("SPLIT: bool = false", "SPLIT: bool = " + on))
    ((crate, path, deps),) = cross.project(source)
    compile(crate, out / path, deps, out)
    program = out / "program"
    done = subprocess.run([str(it) for it in [compiler, "link", "--library-crates", LIBS, "--crate-name", crate, "--output", program, "--unproved", *(work / f"{c}.object" for c in cross.LIBRARY), out / f"{crate}.object"]], capture_output=True, text=True)
    print("link", done.returncode, done.stderr[:4000])
    program.chmod(0o755)
    rattles.append(program)
bad = 0
for size, note in ((1, 0), (10, 0), (20000, 0), (30, 170)):
    for split in (False, True):
        whole = live.encode({str(k): measure.order(k, split, note) for k in range(size)})
        one = live.encode(measure.order(size - 1, split, note))
        for state in (whole, one, "null"):
            for which in (0, 1):
                actions = ["migrate", "view", "look"] if state != "null" else ["migrate"]
                if state != "null" and split == bool(which):
                    actions += [f"add_{size - 1}_{i}" for i in range(3)]
                for action in actions:
                    a, b = (subprocess.run([p[which], action], input=state + "\n", capture_output=True, text=True) for p in (rusts, rattles))
                    same = (a.returncode, a.stdout) == (b.returncode, b.stdout) and a.returncode == 0
                    bad += not same
                    if not same or size == 1:
                        print(size, split, which, action, "same" if same else "DIFFERENT", a.returncode, b.returncode, a.stdout[:150], b.stdout[:150], b.stderr[:300], flush=True)
print("different:", bad)
for kind in ("page", "keyed"):
    for way in measure.WAYS:
        print(json.dumps(measure.run(kind, way, rattles, 1000, 0, 1, 1)), flush=True)
sys.exit(bool(bad))
