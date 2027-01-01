#!/usr/bin/env python3
# SPDX-License-Identifier: Apache-2.0
"""Inventory direct test declarations and replay portable cases outside rattle/tests."""
import argparse
import ast
import csv
import json
from concurrent.futures import ThreadPoolExecutor
from hashlib import sha256
from pathlib import Path
import subprocess
import sys
import tempfile
import time

HERE = Path(__file__).resolve().parent
REPO = HERE.parents[2]
REV = "5682cfff3f6e0c4182c35f7bc048be98712c1c17"
AREAS = ("compiler", "library", "examples", "tools", "bootstrap")
LIB = {"core", "os", "access", "heap", "global", "alloc", "std"}


def literal(node, env):
    """Only the expressions used in the pinned macros. Never execute BUILD files."""
    if isinstance(node, ast.Name):
        return env[node.id]
    if isinstance(node, ast.BinOp) and isinstance(node.op, ast.Add):
        return literal(node.left, env) + literal(node.right, env)
    if isinstance(node, ast.Call) and isinstance(node.func, ast.Attribute) and node.func.attr == "removesuffix":
        return literal(node.func.value, env).removesuffix(ast.literal_eval(node.args[0]))
    return ast.literal_eval(node)


def bindings(folder, loop):
    source = loop.iter
    if isinstance(source, ast.Call) and isinstance(source.func, ast.Attribute) and source.func.attr == "items":
        values = [(ast.literal_eval(k), literal(v, {"CORE": ["//library/core"]}))
                  for k, v in zip(source.func.value.keys, source.func.value.values)]
    elif isinstance(source, ast.Call) and isinstance(source.func, ast.Name) and source.func.id == "glob":
        pattern, = ast.literal_eval(source.args[0])
        values = sorted(p.name for p in folder.glob(pattern))
    else:
        values = ast.literal_eval(source)
    for value in values:
        if isinstance(loop.target, ast.Name):
            yield {loop.target.id: value}
        else:
            yield dict(zip((n.id for n in loop.target.elts), value, strict=True))


def declarations(build):
    tree = ast.parse(build.read_text())
    loops = {n.elt: n.generators for n in ast.walk(tree) if isinstance(n, ast.ListComp)}
    for node in ast.walk(tree):
        if not isinstance(node, ast.Call) or not isinstance(node.func, ast.Name):
            continue
        kind = node.func.id
        if not kind.endswith("_test"):
            continue
        args = {kw.arg: kw.value for kw in node.keywords}
        if kind == "program_test" and "program" in args:
            kind = "case_runner_test"
        envs = [{}]
        if node in loops:
            loop, = loops[node]
            envs = bindings(build.parent, loop)
        for env in envs:
            env["OVERFLOWED"] = 133
            name = literal(args["name"], env)
            if kind in {"program_test", "printing_test"}:
                name += "_test"
            values = {}
            if kind in {"program_test", "errors_test"}:
                values = {key: literal(value, env) for key, value in args.items()}
            yield name, kind, values


def inventory(root):
    for area in AREAS:
        for path in sorted((root / area).rglob("BUILD.bazel")):
            for name, kind, args in declarations(path):
                package = path.parent.relative_to(root)
                yield f"//{package}:{name}", kind, package, args


def diagnostics(root, kit, package, args):
    src = args["src"]
    command = [kit / "bin/rattle-host", "object", "--baseline", "--crate-name", "app", "--output", "/dev/null"]
    deps = [d.removeprefix("//library/") for d in args.get("deps", [])]
    if not deps:
        command += ["--library-crates", "app"]
    for part in ("interface", "codegen-interface"):
        for dep in deps:
            command += ["--" + part, kit / "lib" / f"{dep}.{part}"]
    done = subprocess.run([*command, src], cwd=root / package, capture_output=True, timeout=60)
    expected = (root / package / args["expected"]).read_bytes()
    ok = done.returncode == 1 and done.stderr == expected
    return "pass" if ok else "fail", done.returncode, sha256(done.stderr).hexdigest()


def manifest(root, folder, rule):
    units = {}

    def add(package, name, args, stem):
        deps = []
        for label in args.get("deps", []):
            path = Path(label.removeprefix("//"))
            if path.name not in LIB and path.name not in units:
                nodes = ast.parse((root / path / "BUILD.bazel").read_text()).body
                library, = [n.value for n in nodes if isinstance(n, ast.Expr) and
                            isinstance(n.value, ast.Call) and getattr(n.value.func, "id", "") == "rattle_library"]
                attrs = {kw.arg: ast.literal_eval(kw.value) for kw in library.keywords}
                if attrs["name"] != path.name:
                    raise ValueError(f"unexpected crate {path}")
                add(path, path.name, attrs, "lib")
            deps.append(path.name)
        if "root" in args:
            source = package / args["root"]
        else:
            source, = [package / "src" / (stem + ext) for ext in (".rt", ".rs")
                       if (root / package / "src" / (stem + ext)).is_file()]
        units[name] = " ".join((name, str(source), *deps))

    add(folder, rule["name"], rule, "main")
    return "\n".join(units.values()) + "\n"


def skip(args):
    return next((k for k in ("o3", "table_space", "target_compatible_with") if args.get(k)), None)


def program(root, kit, package, args):
    if reason := skip(args):
        return "skip", "-", reason
    with tempfile.TemporaryDirectory() as work:
        out = Path(work) / "program"
        with tempfile.NamedTemporaryFile(mode="w", dir=root, suffix=".crates") as project:
            project.write(manifest(root, package, args))
            project.flush()
            done = subprocess.run([sys.executable, "-B", root.parent / "macos/bootstrap/build.py", kit,
                                   project.name, "-o", out], capture_output=True, timeout=90)
        if done.returncode:
            return "build", done.returncode, done.stderr.decode(errors="replace").strip().rpartition("\n")[2]
        script = "\n".join("ulimit " + s + " || exit 99" for s in args.get("ulimits", ["-s 8192"]))
        data = (root / package / args["input"]).read_bytes() if "input" in args else b""
        expected = (root / package / args["output"]).read_bytes() if "output" in args else b""
        command = ["/bin/sh", "-c", script + '\nexec "$1" "$2"', "sh", out, work]
        if args.get("signal") == "TERM":
            # Upstream sends TERM after the first write. Keep the child under a timeout.
            with tempfile.TemporaryFile() as output, tempfile.TemporaryFile() as errors:
                with subprocess.Popen(command, cwd=root, stdin=subprocess.DEVNULL,
                                      stdout=output, stderr=errors) as process:
                    try:
                        end = time.monotonic() + 30
                        while process.poll() is None and not output.tell() and time.monotonic() < end:
                            time.sleep(.01)
                        if output.tell():
                            process.terminate()
                        process.wait(timeout=10)
                    finally:
                        if process.poll() is None:
                            process.kill()
                    output.seek(0)
                    errors.seek(0)
                    done = subprocess.CompletedProcess(command, process.returncode, output.read(), errors.read())
        else:
            done = subprocess.run(command, input=data, capture_output=True, cwd=root, timeout=90)
        status = done.returncode if done.returncode >= 0 else 128 - done.returncode
        ok = status == args.get("status", 0) and done.stdout == expected
        if not ok:
            print(package, "wanted", args.get("status", 0), expected[:80], "got", status,
                  done.stdout[:80], done.stderr[:200], file=sys.stderr)
        return "pass" if ok else "fail", status, sha256(done.stdout).hexdigest()


def check_rows(root, rows, record):
    """Check that the receipt has exactly one result per case and agrees with each fixture."""
    expected = {}
    for label, kind, package, rule in rows:
        if kind == "errors_test":
            digest = sha256((root / package / rule["expected"]).read_bytes()).hexdigest()
            expected[label] = ["pass", "1", digest]
        if kind == "program_test":
            if reason := skip(rule):
                expected[label] = ["skip", "-", reason]
            else:
                data = (root / package / rule["output"]).read_bytes() if "output" in rule else b""
                expected[label] = ["pass", str(rule.get("status", 0)), sha256(data).hexdigest()]
    for label, *values in record:
        if values != expected.pop(label, None):
            raise ValueError(f"duplicate, unknown or mismatched result: {label}")
    if expected:
        raise ValueError(f"missing result: {next(iter(expected))}")


def check_record(root, rows):
    with (HERE / "cases.tsv").open() as stream:
        lines = csv.reader(stream, delimiter="\t")
        next(lines)
        check_rows(root, rows, lines)
    # The fresh Mac run gave exactly the first three columns of the Linux report.
    # This digest is the Mac TSV's, including its header and trailing LF.
    linux = root.parent / "arm64-evidence/dr/fixtures/results.tsv"
    new = "".join("\t".join(line.split("\t")[:3]) + "\n" for line in linux.read_text().splitlines())
    if sha256(new.encode()).hexdigest() != "e658304028f0dae016151c0a264fa4a9b9eaa0b290c0df772ac56687f09b4d94":
        raise ValueError("AnTT fixture results differ")
    previous = REPO / "macos/proofs/compatibility/results.tsv"
    with previous.open() as stream:
        cases = list(csv.DictReader(stream, delimiter="\t"))
    if len(cases) != 14:
        raise ValueError("expected 14 compatibility records")
    for case in cases:
        digest = sha256((root.parent / case["file"]).read_bytes()).hexdigest()
        if digest != case["SHA256"] or case["macOS new"] != case["expected"]:
            raise ValueError(f"unmatched compatibility record: {case['file']}")
    print("973 declarations, 70 diagnostics, 130 baseline runs, 5 exclusions")
    print("AnTT new column matches Mac digest, 14 earlier Mac inputs and answers match")


def check_kit(kit):
    delivery = json.loads((REPO / "community/mac-reproduction/0.4.2-delivery.json").read_text())
    if delivery["source"] != REV or (kit / "SOURCE").read_text().strip() != REV:
        raise ValueError("expected kit 0.4.2")
    files = {path: h for path, h in delivery["installed"].items() if path.startswith(("bin/", "lib/"))}
    if len(files) != 29:
        raise ValueError("expected eight tools and 21 library files")
    for path, digest in files.items():
        if sha256((kit / path).read_bytes()).hexdigest() != digest:
            raise ValueError(f"kit file differs: {path}")


def cargo(antt):
    command = ["cargo", "metadata", "--no-deps", "--format-version", "1", "--offline", "--locked",
               "--manifest-path", antt / "Cargo.toml"]
    data = json.loads(subprocess.check_output(command))
    for package in sorted(data["packages"], key=lambda p: p["name"]):
        for target in package["targets"]:
            if target["test"]:
                kind, = target["kind"]
                option = "--lib" if kind == "lib" else f"--{kind} {target['name']}"
                print(f"cargo test --locked -p {package['name']} {option}")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("release", type=Path, help="fresh git archive of 5682cfff3 (see README)")
    parser.add_argument("--kit", type=Path)
    group = parser.add_mutually_exclusive_group()
    group.add_argument("--run", choices=["program_test", "errors_test"])
    group.add_argument("--check", action="store_true")
    group.add_argument("--cargo", action="store_true")
    parser.add_argument("--jobs", type=int, default=1)
    args = parser.parse_args()
    root = args.release.resolve() / "rattle"
    if args.cargo:
        return cargo(root.parent / "antt")
    rows = list(inventory(root))
    names = "".join(f"{label}\t{kind}\n" for label, kind, _, _ in rows)
    if sha256(names.encode()).hexdigest() != "2adc59c2b0726868baa177c9246e64fc30db281fb193582751303cadfa7b82e0":
        parser.error("test declarations differ from the 0.4.2 inventory")
    if args.kit:
        kit = args.kit.resolve()
        check_kit(kit)
    if args.check:
        return check_record(root, rows)
    if not args.run:
        print(names, end="")
        return
    if not args.kit:
        parser.error("--run requires --kit")

    def check(row):
        label, kind, package, rule = row
        try:
            run = diagnostics if kind == "errors_test" else program
            return label, *run(root, kit, package, rule)
        except subprocess.TimeoutExpired:
            return label, "timeout", "-", "-"

    bad = False
    with ThreadPoolExecutor(args.jobs) as pool:
        for row in pool.map(check, (r for r in rows if r[1] == args.run)):
            print(*row, sep="\t", flush=True)
            bad |= row[1] not in ("pass", "skip")
    sys.exit(int(bad))


if __name__ == "__main__":
    main()
