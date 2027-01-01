# SPDX-License-Identifier: Apache-2.0
"""Trace backend choices using a trusted release generation in a fresh directory."""
import hashlib
import json
from pathlib import Path
import shutil
import subprocess
import sys

HERE = Path(__file__).resolve().parent
LIBS = "core,os,access,heap,global,alloc,std"


def digest(path):
    with path.open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def instrument(folder):
    def insert(module, anchor, code):
        path = folder / module
        text = path.read_text()
        if text.count(anchor) != 1:
            raise ValueError(f"unsupported compiler trace site in {module}")
        path.write_text(text.replace(anchor, code + anchor))

    insert("part.rt", "    let offered = units::offered", '''    for unit in &units {
        for f in unit.functions() {
            eprintln!("Name {} {}", f.id().to_bits(), f.name().as_str());
        }
    }
''')
    insert("backend.rt", "            return Some(compiled);",
           '            eprintln!("O3 {} {}", id.to_bits(), compiled.code.bytes().len());\n')
    insert("backend.rt", "        if compiled.is_none() {",
           '        eprintln!("Quick {} {}", id.to_bits(), compiled.is_some());\n')


def guest(path, size):
    """Hash the guest up to the separately relocated syscall veneers."""
    sys.path.insert(0, str(HERE.parent))
    import macho
    files = {}
    _, sections = macho.layout(path, 2, file_ranges=files)
    if not 0 < size <= sections["__RTEXT", "__text"][1]:
        raise ValueError("invalid guest text size")
    result = {}
    with path.open("rb") as stream:
        for name in ("__RRO", "__RTEXT", "__RDATA"):
            start, length = files[name]
            stream.seek(start)
            if name == "__RTEXT":
                length = size
            data = stream.read(length)
            if len(data) != length:
                raise ValueError("truncated release guest")
            result[name] = hashlib.sha256(data).hexdigest()
    return result


def trace(kit, generation, work, receipt, *, sources=None, traced_link=None, traced_worker=None):
    """Log specialization and optionally capture the inputs to the link."""
    from mode import first_quick
    compiler = kit / "bin/rattle-host"
    if not first_quick(receipt) or digest(compiler) != receipt["inputs"]["compiler"]:
        raise ValueError("replay needs the same compiler and a first attempt success")
    manifest = generation / "generation.json"
    record = json.loads(manifest.read_text())
    size = record["verified"]["text_size"]
    original = generation / "rattle"
    identity = guest(compiler, size)
    if (record["status"] != "complete" or digest(original) != record["outputs"]["rattle"]
            or guest(original, size) != identity):
        raise ValueError("release compiler guest differs from installed kit")
    graph = {u["name"]: u["deps"] for u in record["units"]}
    graph["replay"] = "core std cli base codegen limits mir_library backend object runtime o3_worker pool encoding".split()

    def verified(name):
        path = generation / "objects" / name
        if digest(path) != record["outputs"]["objects/" + name]:
            raise ValueError(f"release object differs from manifest: {name}")
        return path

    src = "compiler/backend/build/specializing/src"
    folder = work / "specializing/src"
    if sources is None:
        frozen = generation.parent / "sources"
        sources = frozen if (frozen / src).is_dir() else HERE.parents[1] / "rattle"
    shutil.copytree(sources / src, folder)
    for path in folder.rglob("*.rt"):
        if digest(path) != record["sources"][src + "/" + str(path.relative_to(folder))]:
            raise ValueError(f"source differs from release: {path.name}")
    instrument(folder)
    if traced_worker is not None:
        traced_worker(folder)
        graph["specializing"] = [*graph["specializing"], "encoding"]

    def run(*cmd, **opts):
        return subprocess.run(cmd, check=True, cwd=work, stdin=subprocess.DEVNULL, **opts)

    scripts = {"specializing": folder / "lib.rt", "replay": HERE / "replay.rt"}
    if traced_link is not None:
        scripts["link"] = traced_link(work, record)
    for name, source in scripts.items():
        flags = []
        for dep in graph[name]:
            flags.extend(["--interface", verified(dep + ".interface"),
                          "--codegen-interface", verified(dep + ".codegen-interface")])
        run(compiler, "object", "--library-crates", LIBS, "--crate-name", name,
            "--output", name + ".object", "--baseline", *flags, source)

    needed = {"replay"}
    for name in reversed(graph):
        if name in needed:
            needed.update(graph[name])
    objects = [name + ".object" if name in scripts else verified(name + ".object")
               for name in graph if name in needed]
    run(compiler, "link", "--library-crates", LIBS, "--crate-name", "replay",
        "--unproved", "--output", "tool.elf", *objects)
    run(kit / "bin/rattle-native", "--image", "tool.elf", "-o", "tool")
    logged = run(work / "tool", text=True, stderr=subprocess.PIPE)
    for key, path in (("image", "replay.elf"), ("transformed.mir", "transformed.mir")):
        if digest(work / path) != receipt["inputs"][key]:
            raise ValueError(f"replay {key} differs from checked build")
    return {"generation_sha256": digest(manifest), "guest_sha256": identity,
            "guest_text_size": size, "log": logged.stderr.splitlines()}


def apply(rows, lines):
    names = {}
    choices = {}
    for line in lines:
        stage, item, value = line.split(" ", 2)
        table = names if stage == "Name" else choices
        if stage not in ("Name", "O3", "Quick") or item in table:
            raise ValueError("unexpected generator trace")
        table[item] = value if stage == "Name" else (stage, value)
    for item, (stage, value) in choices.items():
        if stage == "Quick" and value == "false":
            continue
        if stage == "Quick" and value != "true":
            raise ValueError("unexpected Quick result")
        hits = [r for r in rows if r["name"] == names[item]
                and (stage == "Quick" or r["size"] == int(value))]
        if (len(hits) != 1 or hits[0]["generator"] not in ("quick or o3", stage.lower())
                or "replay_item" in hits[0]):
            raise ValueError(f"cannot uniquely match {stage} item {item}")
        hits[0].update(generator=stage.lower(), replay_item=item)
    if any(r["generator"] == "quick or o3" for r in rows):
        raise ValueError("replay left an ambiguous function")


def checked(kit, generation, source, work, binary, strict):
    """Keep the original hints until the independent replay has finished."""
    sys.path.insert(0, str(kit / "share/rattle/host"))
    import build
    from proof import project_files
    from proof_cache import directory

    crates = build.roots(source)
    checked = build.inputs(source, crates)
    projects = project_files(crates)
    for specs, proofs in projects.values():
        for path in (*specs.values(), *proofs.values()):
            checked[path] = build.digest(path)
    record = build.link_verdict(work, binary, crates, checked, False, projects,
                                directory(), "quick", strict)
    build.require_unchanged(checked, "during compilation")
    if projects != project_files(crates):
        raise ValueError("project proof file list changed during compilation")
    (work / "program.mir").rename(work / "verdict.mir")
    if digest(work / "verdict.mir") != record["inputs"]["verdict.mir"]:
        raise ValueError("unexpected checked MIR")
    diagnostic = work / "diagnostic"
    diagnostic.mkdir()
    shutil.copyfile(work / "verdict.mir", diagnostic / "replay.mir")
    paths = [str(work / (name + ".bodies")) for name, _, _ in crates]
    (diagnostic / "hints.txt").write_text("\n".join(paths) + "\n")
    return record, trace(kit, generation, diagnostic, record)
