#!/usr/bin/env python3
# SPDX-License-Identifier: Apache-2.0
"""Replay just the two O3 exclusions of the 0.4.2 baseline inventory."""
import argparse
from hashlib import sha256
import json
from pathlib import Path
import subprocess
import sys
import tempfile

from portable import REPO, REV, check_kit, declarations


def digest(path):
    return sha256(path.read_bytes()).hexdigest()


def checked(kit, project, program):
    record = project.parent / "record.json"
    subprocess.run([kit / "bin/rattle-mac", project, "-o", program, "--o3", "--no-fallback",
                    "--record", record], check=True, stdin=subprocess.DEVNULL, timeout=300)
    result = json.loads(record.read_text())
    if (result["compiler_revision"] != REV or result["settings"] != ["-O3", "--whole-program"]
            or result["attempt"] != 1 or result["retries"] or result["fallbacks"]
            or not result["file_check"] or result["inputs"]["output"] != digest(program)
            or result["inputs"]["source/exposed"] != digest(project.parent / "src/main.rt")):
        raise ValueError("unexpected O3 verdict record")
    return result


def unproved(kit, project, program):
    # The launcher reserves --o3 for proofs. Use the same kit's crate graph and compiler.
    sys.path.insert(0, str(kit / "share/rattle/host"))
    import build

    crates = build.roots(project)
    flags = ["--unproved", "-O3", "--whole-program", "--no-fallback", "--notes"]
    image = project.parent / "wide.elf"
    # The unproved compiler embeds source filenames. Keep the temporary path out of the image.
    roots = [name + "=" + ",".join([str(path), *deps]) for name, path, deps in crates[:-1]]
    main, source, deps = crates[-1]
    roots.append(main + "=" + ",".join([str(source.relative_to(project.parent)), *deps]))
    libs = ",".join(name for name, _, _ in crates[:-1])
    compiler, linker = kit / "bin/rattle-host", kit / "bin/rattle-native"
    done = subprocess.run([compiler, "build", *flags, "--threads", "2", "--library-crates", libs,
                           "--crate-name", main, "--output", image, *roots], cwd=project.parent,
                          stdin=subprocess.DEVNULL, stderr=subprocess.PIPE, text=True, timeout=300)
    if done.returncode or done.stderr.splitlines() != [
            "note: this build checks no proof, so no theorem covers it"]:
        raise ValueError(f"unexpected unproved build ({done.returncode}): {done.stderr}")
    subprocess.run([linker, "--image", image, "-o", program], check=True, timeout=30)
    files = {"source/wide_fields_optimized": source, "compiler": compiler,
             "linker": linker, "image": image, "output": program}
    return {"flags": flags, "stderr": done.stderr.strip(),
            "inputs": {name: digest(path) for name, path in files.items()}}


def replay(kit, work, package, name):
    (work / "src").mkdir()
    for path in ("BUILD.bazel", "src/main.rt"):
        content = subprocess.check_output(["git", "show", f"{REV}:rattle/{package}/{path}"], cwd=REPO)
        (work / path).write_bytes(content)
    rule, = [args for label, kind, args in declarations(work / "BUILD.bazel")
             if kind == "program_test" and label == name + "_test"]
    if not rule["o3"] or not rule["whole_program"]:
        raise ValueError(f"expected a whole program O3 case: {name}")
    project, program = work / "test.crates", work / "program"
    deps = [dep.removeprefix("//library/") for dep in rule.get("deps", [])]
    project.write_text(" ".join([name.partition(".")[0], "src/main.rt", "core", *deps]) + "\n")
    compile_case = checked if rule.get("proved", True) else unproved
    receipt = compile_case(kit, project, program)
    scratch = work / "tmp"
    scratch.mkdir()
    run = subprocess.run(["/bin/sh", "-c", 'ulimit -s 8192 && exec "$1" "$2"', "sh", program, scratch],
                         cwd=work, stdin=subprocess.DEVNULL, capture_output=True, timeout=30)
    if run.returncode != rule.get("status", 0) or run.stdout or run.stderr:
        raise ValueError(f"unexpected result: {run}")
    return {"build": receipt, "exit": run.returncode, "stdout_bytes": len(run.stdout),
            "stderr_bytes": len(run.stderr)}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("kit", type=Path)
    kit = parser.parse_args().kit.resolve(strict=True)
    check_kit(kit)
    report = {"revision": REV}
    for package, name in [("compiler/backend/tests/exposed", "exposed.o3"),
                          ("compiler/backend/abi/tables/tests/wide_fields", "wide_fields_optimized")]:
        with tempfile.TemporaryDirectory() as work:
            report[f"//{package}:{name}_test"] = replay(kit, Path(work), package, name)
    print(json.dumps(report, indent=2, sort_keys=True))


if __name__ == "__main__":
    main()
