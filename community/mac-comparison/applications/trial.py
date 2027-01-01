#!/usr/bin/env python3
# SPDX-License-Identifier: Apache-2.0
"""Compare installed generators on the same applications. Run only trusted sources."""
import argparse
from collections import Counter
from datetime import date
import hashlib
import json
import re
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import time
import zlib

HERE = Path(__file__).resolve().parent
MAC = HERE.parents[2] / "macos"
FALLBACK = MAC / "bench/fallback"
sys.path[:0] = [str(p) for p in (HERE.parent, MAC, MAC / "raytracer", MAC / "compression", MAC / "modes")]
from measure import metadata, timed
from freeze import digest
import build as codec
import check as picture
import cross
import demo
import mode
import macho
import validate

ARGS = {"compress": ["6"], "demo": ["fast", "town", "64", "36"], "numbers": ["100000", "1"]}
FLAGS = {"o3": ["-O3", "--whole-program", "--no-fallback"], "baseline": ["--baseline"]}
ROUTES = [*FLAGS, "mpe"]


def stage(folder, app):
    """Use the same application crates as the compression, ray tracer and fallback trials."""
    rows = []
    if app == "numbers":
        shutil.copyfile(FALLBACK / "programs/numbers.rs", folder / "numbers.rs")
        rows.append("numbers numbers.rs std")
    else:
        if app == "compress":
            crates = [(n, codec.root(n), ["std", *codec.CRATES[n][1]]) for n in codec.needed(app)]
        else:
            crates = [(n, demo.ROOT / path / "src" / ("main.rt" if n == app else "lib.rt"),
                       [d for d in deps if d != "core"])
                      for n, (path, deps, _) in demo.crates().items() if not path.startswith("library/")]
        for name, path, deps in crates:
            shutil.copytree(path.parent, folder / name / "src")
            rows.append(" ".join([name, f"{name}/src/{path.name}", *deps]))
    (folder / "app.crates").write_text("\n".join(rows) + "\n")
    return sources(folder)


def sources(folder):
    h = hashlib.sha256()
    for path in sorted(folder.rglob("*")):
        if path.relative_to(folder).parts[0] in ("app.build", "home", "tmp", "explicit.crates"):
            continue
        if path.suffix in (".rt", ".rs", ".crates") and path.is_file():
            h.update(f"{path.relative_to(folder)} {digest(path)}\n".encode())
    return h.hexdigest()


def commands(folder, kit, mpe, route):
    if route == "mpe":
        manifest = folder / "app.crates"
        # cross.project supplies core implicitly. MPE needs it named for
        # the ray tracer crates that have no dependency on std.
        units = cross.project(manifest)
        if units[-1][0] == "demo":
            manifest = folder / "explicit.crates"
            manifest.write_text("".join(" ".join([n, str(p), *deps]) + "\n" for n, p, deps in units))
            if cross.project(manifest) != units:
                raise ValueError("the explicit manifest changed the dependency graph")
        return [[mpe, manifest.name, "-o", "app"]]
    library = kit / "share/rattle/library"
    crates = [(n, library / n / "src/lib.rt", deps) for n, deps in cross.LIBRARY.items()]
    crates.extend(cross.project(folder / "app.crates"))
    return [[kit / "bin/rattle-host", "build", "--unproved", "--threads", "2", "--target", "aarch64-linux",
             "--notes", *FLAGS[route], "--library-crates", ",".join(cross.LIBRARY),
             "--crate-name", crates[-1][0], "--output", "app.elf",
             *(name + "=" + ",".join([str(path), *deps]) for name, path, deps in crates)],
            [kit / "bin/rattle-native", "--image", "app.elf", "-o", "app"]]


def build_one(directory, app, route, kit, mpe):
    folder = directory / f"{app}-{route}"
    folder.mkdir()
    source = stage(folder, app)
    home, temp = folder / "home", folder / "tmp"
    home.mkdir()
    temp.mkdir()
    first = mpe.parent if route == "mpe" else kit / "bin"
    env = {"HOME": str(home), "PATH": f"{first}:/opt/homebrew/bin:/usr/bin:/bin:/usr/sbin:/sbin",
           "TMPDIR": str(temp), "LC_ALL": "C", "LANG": "C"}
    record = dict(app=app, route=route, source_sha256=source, steps=[])
    for i, cmd in enumerate(commands(folder, kit, mpe, route)):
        log = folder / f"step-{i}.log"
        result, _, _ = timed(cmd, folder, env, log, 600)
        record["steps"].append(dict(tool=cmd[0].name, **result))
        if result["exit"]:
            break
    if sources(folder) != source:
        raise ValueError(f"{app} sources changed during build")
    exe = folder / "app"
    if not result["exit"] and exe.is_file():
        record.update(executable_sha256=digest(exe), bytes=exe.stat().st_size)
    (folder / "build.json").write_text(json.dumps(record, indent=2) + "\n")
    if "executable_sha256" not in record:
        raise ValueError(f"{app} {route}: build failed, see {log}")
    print(app, route, record["bytes"], "bytes", flush=True)


def sha(data):
    return hashlib.sha256(data).hexdigest()


def corpus(copies):
    paths = [codec.root(n).parent for n in codec.needed("compress")]
    return b"".join(p.read_bytes() for root in paths for p in sorted(root.rglob("*.rt"))) * copies


def verify_output(app, args, data, output):
    if app == "compress":
        decoder = zlib.decompressobj()
        decoded = decoder.decompress(output) + decoder.flush()
        if not decoder.eof or decoder.unused_data or decoded != data:
            raise ValueError("incomplete stream, trailing bytes or incorrect decoded file")
        return sha(decoded)
    if app == "demo":
        kind, scene, width, height = args
        picture.check_size(app, output, int(width), int(height))
        reference = json.loads(picture.PICTURES.read_text())["pictures"][f"{kind} {scene} {width}x{height}"]
    elif app == "numbers" and args == ["5000000", "1"]:
        reference = "a9da8964e9e6f9e13c7eea7ce369f7acc2c8ca35ba6be385d68cb4fcc8e6029f"
    elif app == "numbers" and args == ARGS["numbers"]:
        reference = json.loads((FALLBACK / "results/cycles.json").read_text())["outputs"]["numbers"]
    else:
        raise ValueError("no independent reference")
    if sha(output) != reference:
        raise ValueError(f"{app} differs from the reference")
    return reference


def execute(folder, app):
    args = ARGS[app]
    data = corpus(8) if app == "compress" else b""
    (folder / "stdin").write_bytes(data)
    with (folder / "stdin").open("rb") as stream:
        started = time.monotonic_ns()
        done = subprocess.run([folder / "app", *args], cwd=folder, stdin=stream, capture_output=True, timeout=180)
        elapsed = time.monotonic_ns() - started
    (folder / "stdout").write_bytes(done.stdout)
    (folder / "stderr").write_bytes(done.stderr)
    record = dict(arguments=args, stdin_bytes=len(data), stdin_sha256=sha(data),
                  wall_ns=elapsed, exit=done.returncode, stderr_bytes=len(done.stderr),
                  stdout_bytes=len(done.stdout), stdout_sha256=sha(done.stdout))
    if done.returncode or done.stderr:
        return dict(record, outcome="execution failed")
    try:
        answer = verify_output(app, args, data, done.stdout)
    except (ValueError, zlib.error) as error:
        return dict(record, outcome=str(error))
    return dict(record, answer_sha256=answer, outcome="matched")


def sample(folder, app):
    """Use a longer input in a separate process. Sampling never enters the timed run."""
    args = {"compress": ["6"], "demo": ["fast", "town", "480", "270"], "numbers": ["5000000", "1"]}[app]
    data = corpus(512) if app == "compress" else b""
    path = folder / "sample.txt"
    with tempfile.TemporaryFile(dir=folder) as stream:
        stream.write(data)
        stream.seek(0)
        with subprocess.Popen([folder / "app", *args], cwd=folder, stdin=stream, stdout=subprocess.PIPE,
                              stderr=subprocess.PIPE) as program:
            probe = subprocess.Popen(["/usr/bin/sample", str(program.pid), "1", "1", "-file", path])
            try:
                output, err = program.communicate(timeout=90)
            except subprocess.TimeoutExpired:
                program.kill()
                raise
            finally:
                probe.wait(timeout=30)
    if program.returncode or err or probe.returncode:
        raise ValueError(f"{app} profile failed")
    answer = verify_output(app, args, data, output)
    return dict(arguments=args, stdin_bytes=len(data), stdin_sha256=sha(data),
                answer_sha256=answer, sample_sha256=digest(path))


def hotspots(report, slide):
    """Only sample's collapsed top frames with five or more hits, never its caller tree."""
    base = re.search(r"^Load Address:\s+(0x\w+)$", report, re.M)
    rows = report.partition("Sort by top of stack, same collapsed (when >= 5):")[2].partition("Binary images")[0]
    hits = Counter()
    for line in rows.splitlines():
        if not re.search(r"\(in app\)\s+load address", line):
            continue
        match = re.search(r"load address (0x\w+) \+ (0x\w+)\s+\[(0x\w+)\]\s+(\d+)\s*$", line)
        if not base or not match:
            raise ValueError("unrecognized sample row")
        load, offset, pc = [int(x, 16) for x in match.groups()[:3]]
        if load != int(base[1], 16) or load + offset != pc or offset % 4 or int(match[4]) < 5:
            raise ValueError("inconsistent sample address or count")
        hits[offset - slide] += int(match[4])
    if not hits:
        raise ValueError("sample found no hot addresses")
    return hits


def attribution(folder):
    image, binary = folder / "app.elf", folder / "app"
    text = (folder / "step-0.log").read_text()
    if any(note in text for note in ("left to the baseline", "try failed", "tries failed",
                                     "the specialized program failed", "the optimized MIR failed")):
        raise ValueError("compiler reports fallback or retry")
    segments = macho.layout(binary, 2)[0]
    delta = segments["__RRO"][0] - segments["__TEXT"][0]
    hits = hotspots((folder / "sample.txt").read_text(), delta)
    data = image.read_bytes()
    roles = Counter()
    found = []
    for name, address, size, offset in validate._functions(data):
        code = data[offset:offset+size]
        generator, role, reason = mode.classify(name, code, address, "o3", {})
        roles[role] += 1
        if role == "fallback":
            raise ValueError(f"{name} fell back to baseline: {reason}")
        points = {p: n for p, n in hits.items() if address <= p < address + size}
        if points:
            if generator != "o3":
                raise ValueError(f"hot {name} attributed to {generator}")
            found.append(dict(name=name, generator=generator, role=role, hits=sum(points.values()),
                              address=address, size=size, sha256=sha(code),
                              hits_by_offset={p - address: n for p, n in points.items()}))
            for p in points:
                del hits[p]
    start, size, _ = segments["__RTEXT"]
    if not found or any(start <= p + segments["__RRO"][0] < start + size for p in hits):
        raise ValueError("unresolved guest sample")
    offsets = validate.check(image, binary, [item["name"] for item in found])
    for item in found:
        item["file_offset"] = offsets[item["name"]]
    return dict(image_sha256=digest(image), functions=dict(roles, fallback=0),
                hot=sorted(found, key=lambda x: -x["hits"]))


def collect(directory, kit, mpe):
    machine = json.loads((directory / "machine.json").read_text())
    machine.pop("inputs")  # The small comparison fixtures do not enter these builds.
    report = dict(date=date.today().isoformat(), machine=machine, proof="none",
                  tools={p.name: digest(p) for p in (kit / "bin/rattle-host", kit / "bin/rattle-native",
                                                     mpe.parent / "rattle", mpe)},
                  flags=FLAGS, results=[])
    for app in ARGS:
        answers = set()
        inputs = set()
        for route in ROUTES:
            folder = directory / f"{app}-{route}"
            row = json.loads((folder / "build.json").read_text())
            exe = folder / "app"
            if (row["app"] != app or row["route"] != route or any(step["exit"] for step in row["steps"])
                    or sources(folder) != row["source_sha256"] or digest(exe) != row["executable_sha256"]
                    or exe.stat().st_size != row["bytes"]):
                raise ValueError(f"{app} {route}: failed build or changed inputs")
            subprocess.run(["/usr/bin/codesign", "--verify", "--strict", exe], check=True)
            if route == "mpe":
                if "rattle-mac: route: plain" not in (folder / "step-0.log").read_text():
                    raise ValueError("unconfirmed MPE route")
                manifest = folder / ("explicit.crates" if app == "demo" else "app.crates")
                if cross.project(manifest) != cross.project(folder / "app.crates"):
                    raise ValueError("dependency graph changed")
                row["driver_manifest_sha256"] = digest(manifest)
            if route == "o3":
                profile = json.loads((folder / "profile.json").read_text())
                if digest(folder / "sample.txt") != profile["sample_sha256"]:
                    raise ValueError("sample changed")
                row["profile"] = dict(**profile, **attribution(folder))
            run = row["run"] = json.loads((folder / "run.json").read_text())
            data, output = (folder / "stdin").read_bytes(), (folder / "stdout").read_bytes()
            if (run["outcome"] != "matched" or run["exit"] or run["stderr_bytes"]
                    or (folder / "stderr").stat().st_size or len(data) != run["stdin_bytes"]
                    or len(output) != run["stdout_bytes"]
                    or sha(data) != run["stdin_sha256"] or sha(output) != run["stdout_sha256"]
                    or run["arguments"] != ARGS[app] or run["wall_ns"] <= 0
                    or verify_output(app, ARGS[app], data, output) != run["answer_sha256"]):
                raise ValueError(f"{app} {route}: failed run or changed output")
            inputs.add((row["source_sha256"], run["stdin_sha256"]))
            answers.add(run["answer_sha256"])
            report["results"].append(row)
        if len(answers) != 1 or len(inputs) != 1:
            raise ValueError(f"{app}: inputs or answers differ")
    (directory / "results.json").write_text(json.dumps(report, indent=2) + "\n")


def measure(ours, mpe, directory):
    machine = metadata(ours, mpe)
    if machine["arch"] != "arm64" or sys.platform != "darwin":
        raise ValueError("use Apple Silicon on macOS")
    kit = ours.resolve().parents[1] / "libexec"
    directory.mkdir()
    (directory / "machine.json").write_text(json.dumps(machine, indent=2))
    for app in ARGS:
        for route in ROUTES:
            build_one(directory, app, route, kit, mpe)
        for route in ROUTES:
            folder = directory / f"{app}-{route}"
            run = execute(folder, app)
            (folder / "run.json").write_text(json.dumps(run, indent=2))
            if run["outcome"] != "matched":
                raise ValueError(f"{app} {route}: {run['outcome']}")
        folder = directory / f"{app}-o3"
        (folder / "profile.json").write_text(json.dumps(sample(folder, app), indent=2))
    collect(directory, kit, mpe)


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("--ours", type=Path, required=True)
    cli.add_argument("--mpe", type=Path, required=True)
    cli.add_argument("directory", type=Path)
    args = cli.parse_args()
    try:
        measure(args.ours, args.mpe, args.directory.resolve())
    except (OSError, KeyError, ValueError, zlib.error, subprocess.SubprocessError) as error:
        cli.exit(1, f"applications: {error}\n")
