import concurrent.futures, os, pathlib, shutil, subprocess, sys, time
sys.path.insert(0, "macos/bench/layouts")
import reuse
compiler, library, work = (pathlib.Path(it).absolute() for it in sys.argv[1:])
compiler.chmod(0o755)
root = reuse.RATTLE
for path in [*root.rglob("*.rt"), *reuse.HERE.rglob("*.rt")]:
    if not path.is_file() or path.is_symlink():
        continue
    text = path.read_text()
    if '"x86_64-linux", "aarch64-linux"' in text:
        path.write_text(text.replace('"x86_64-linux", "aarch64-linux"', '"x86_64-linux"'))
shutil.rmtree(root / "library")
shutil.copytree(library, root / "library")
reuse.PEER_ROOT = reuse.PEER_ROOT.replace(', "aarch64-linux"', "")
work.mkdir(parents=True)
reuse.fetch(work)
LIBS = ",".join(reuse.cross.LIBRARY)
failed = False
for name, counting in (("O3", False), ("counting", True)):
    folder = reuse.stage(work, counting)
    out = work / f"out-{name}"
    out.mkdir()
    units = reuse.crates(folder, counting)
    states, start = {}, time.time()
    pool = concurrent.futures.ThreadPoolExecutor(os.cpu_count())
    def step(kind, crate, source, deps, bad):
        if any(b in bad for b in deps):
            return None
        command = [compiler, kind, "--library-crates", LIBS, "--crate-name", crate, "--output", out / f"{crate}.{kind}"]
        if kind == "object":
            command.append("--baseline")
        for dep in deps:
            command += ["--interface", out / f"{dep}.interface", "--codegen-interface", out / f"{dep}.codegen-interface"]
        done = subprocess.run([str(it) for it in [*command, source]], stdin=subprocess.DEVNULL, capture_output=True, cwd=root)
        if done.returncode:
            print(f"::group::{crate} {kind} {done.returncode}\n{done.stderr.decode()[:9000]}\n::endgroup::", flush=True)
        return done.returncode == 0
    bad, objects = set(), []
    for crate, source, deps in units:
        good = [f.result() for f in [pool.submit(step, kind, crate, source, deps, bad) for kind in ("interface", "codegen-interface")]]
        if not all(good):
            bad.add(crate)
            print("bad", crate, good, flush=True)
        objects.append((crate, pool.submit(step, "object", crate, source, deps, bad)))
    wrong = [crate for crate, it in objects if not it.result()]
    print(name, "objects failed:", wrong, f"{time.time() - start:.0f} s", flush=True)
    if wrong:
        failed = True
        continue
    program = work / f"reuse-{name}"
    done = subprocess.run([str(it) for it in [compiler, "link", "--library-crates", LIBS, "--crate-name", "reuse", "--output", program, "--unproved", *(out / f"{c}.object" for c, *_ in units)]], capture_output=True)
    print(done.returncode, done.stderr.decode()[:4000])
    program.chmod(0o755)
if failed:
    sys.exit(1)
for workload in ("closed", "unused", "generic"):
    for engine in reuse.ENGINES:
        for program in ("O3", "counting"):
            done = subprocess.run([str(work / f"reuse-{program}"), engine, workload, "1"], capture_output=True)
            print(program, engine, workload, done.returncode, done.stdout.decode(), done.stderr.decode()[:2000], flush=True)
reuse.WORKLOADS = ("closed", "unused", "generic")
import types, json
print(json.dumps(reuse.check(types.SimpleNamespace(work=work)), indent=1))
