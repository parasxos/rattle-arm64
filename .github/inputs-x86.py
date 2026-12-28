import os, pathlib, subprocess, sys
sys.path.insert(0, "macos")
import cross
compiler, library, work = (pathlib.Path(it).absolute() for it in sys.argv[1:])
compiler.chmod(0o755)
work.mkdir()
LIBS = ",".join(cross.LIBRARY)
units = [(n, library / n / "src/lib.rt", d) for n, d in cross.LIBRARY.items()]
source = pathlib.Path("macos/bench/inputs/inputs.rs").absolute()
units.append(("app", source, ("core", "std")))
for crate, path, deps in units:
    for kind in ("interface", "codegen-interface", "object"):
        command = [compiler, kind, "--library-crates", LIBS, "--crate-name", crate, "--output", work / f"{crate}.{kind}"]
        if kind == "object":
            command.append("--baseline")
        for dep in deps:
            command += ["--interface", work / f"{dep}.interface", "--codegen-interface", work / f"{dep}.codegen-interface"]
        done = subprocess.run([str(it) for it in [*command, path]], stdin=subprocess.DEVNULL, capture_output=True, text=True)
        print(crate, kind, done.returncode, done.stderr[:9000], flush=True)
        if done.returncode:
            sys.exit(1)
program = work / "program"
done = subprocess.run([str(it) for it in [compiler, "link", "--library-crates", LIBS, "--crate-name", "app", "--output", program, "--unproved", *(work / f"{c}.object" for c, *_ in units)]], capture_output=True, text=True)
print("link", done.returncode, done.stderr[:4000])
program.chmod(0o755)
rust = work / "rust"
subprocess.run(["rustc", "--edition", "2024", "-C", "opt-level=3", source, "-o", rust], check=True)
bad = 0
for case in """heap random 30000|heap few 30000|heap rising 30000|heap falling 30000|heap nearly 30000|library random 30000
library few 30000|library rising 30000|library falling 30000|library nearly 30000|small even 100000|small skewed 100000
small runs 100000|large even 100000|large skewed 100000|large runs 100000|sum whole 100000|sum wide 100000|sum tiny 100000
matrix unit 32|bodies unit 5|bodies unit 40""".replace("\n", "|").split("|"):
    a, b = (subprocess.run([p, *case.split(), "11", "3", "2"], capture_output=True, text=True) for p in (rust, program))
    same = [l.split()[0] for l in a.stdout.splitlines()] == [l.split()[0] for l in b.stdout.splitlines()]
    bad += not same
    print(case, "same" if same else "DIFFERENT", a.stdout.split(), b.stdout.split(), b.returncode, b.stderr[:500], flush=True)
sys.exit(bool(bad))
