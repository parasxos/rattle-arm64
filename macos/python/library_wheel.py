#!/usr/bin/env python3
# SPDX-License-Identifier: Apache-2.0
"""Check a trusted library with the Mac kit and bundle its Python bindings in a wheel."""
import argparse
import ast
import hashlib
import json
import keyword
from pathlib import Path
import re
import shutil
import subprocess
import sys
import tempfile

HERE = Path(__file__).resolve().parent
LIB = HERE.parent / "library"
sys.path[:0] = [str(HERE), str(LIB), str(LIB / "python")]
from rattle_py import _platform
from rattle_py._kit import discover
from rattle_py._wheel import write_wheel
import verify
import package


def stub(api):
    """Match the positional calling convention of library/python/calls.py."""
    def value(kind):
        if kind in package.calls.SCALARS:
            return {"bool": "bool", "char": "str", "f32": "float", "f64": "float"}.get(kind, "int")
        return kind or "None"

    def argument(label, form, mutable, kind):
        annotation = value(kind)
        if form == "slice":
            annotation = "_ct.Array" if kind not in package.calls.SCALARS else "memoryview"
            if kind == "u8":
                annotation = "_t.Union[bytearray, memoryview]" if mutable else "_t.Union[bytes, bytearray, memoryview]"
        elif mutable and kind in package.calls.SCALARS:
            annotation = "_ct." + package.calls.SCALARS[kind].__name__
        if form == "option":
            annotation = "_t.Optional[" + annotation + "]"
        return f"{label}: {annotation}"

    lines = ["import ctypes as _ct", "import typing as _t", ""]
    for name, fields in api["records"]:
        params = [f"{label}: {value(kind)}" for label, kind in fields]
        lines += [f"class {name}(_ct.Structure):", *("    " + item for item in params)]
        if params:
            lines += ["    @_t.overload", "    def __init__(self) -> None: ...", "    @_t.overload",
                      "    def __init__(self, /, " + ", ".join(params) + ") -> None: ..."]
    for name, params, result in api["functions"]:
        # Calls are positional only. A Rattle parameter can be a Python
        # keyword (for example the buffer named "from" in shapes.rt).
        synthetic = any(keyword.iskeyword(p[0]) or not p[0].isidentifier() for p in params)
        listed = ", ".join(argument(f"arg{i}" if synthetic else label, *kind)
                           for i, (label, *kind) in enumerate(params, start=1))
        lines.append(f"def {name}({listed}{', /' if params else ''}) -> {value(result)}: ...")
    text = "\n".join(lines) + "\n"
    ast.parse(text)
    return text


def sha(path):
    with path.open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def wheel(kit, source, output, name):
    if not re.fullmatch(r"[a-z][a-z0-9]*(?:_[a-z0-9]+)*", name) or keyword.iskeyword(name):
        raise ValueError("choose a lowercase Python module name with single internal underscores")
    if source.suffix != ".crates":
        raise ValueError("expected a library .crates manifest")
    compiler = kit / "bin/rattle-host"
    with tempfile.TemporaryDirectory(prefix="rattle-library-") as tmp:
        work = Path(tmp).resolve()
        src = work / "sources"
        if source.parent in work.parents:
            raise ValueError("use a dedicated project folder")
        shutil.copytree(source.parent, src, symlinks=True)
        if any(f.is_symlink() for f in src.rglob("*")):
            raise ValueError("choose a library folder without symbolic links")
        manifest = src / source.name
        report = work / "report"
        if not verify.verify(kit, manifest, report):
            raise ValueError("library check failed\n" + (report / "goals.txt").read_text())
        # Compile from the same private snapshot as the checker. The second
        # invocation is explicitly unproved, even when the source check passed.
        options = argparse.Namespace(compiler=compiler, library=kit / "share/rattle/library",
                                     mode="--baseline", image=None)
        subprocess.run(verify.cross.command(options, manifest, work), cwd=work, check=True)
        module = work / "module"
        package.package(manifest, [], work / "image.s", name, module)
        api = json.loads((module / "api.json").read_text())
        library = module / api["library"]
        tag = _platform(library, dylib=True)
        (module / "__init__.pyi").write_text(stub(api))
        (module / "py.typed").touch()
        receipt = {
            "checked": "Rattle library contracts, theorems and typing",
            "assumptions": (report / "assumptions.txt").read_text().splitlines(),
            "native_library_proved": False,
            "kit_source": (kit / "SOURCE").read_text().strip(),
            "compiler_sha256": sha(compiler),
            "library_sha256": sha(library),
            "manifest_sha256": sha(manifest),
            "mir_sha256": {f.name: sha(f) for f in sorted((report / "mir").glob("*.mir"))},
        }
        (module / "proof-scope.json").write_text(json.dumps(receipt, indent=2) + "\n")
        files = {f"{name}/{f.name}": (f.read_bytes(), 0o644) for f in module.iterdir()}
        notices = [kit / "LICENSE", kit / "NOTICE", *(kit / "notices").rglob("*")]
        for f in notices:
            if f.is_file():
                files[f"{name}-0.1.0.dist-info/licenses/{f.relative_to(kit)}"] = (f.read_bytes(), 0o644)
        return write_wheel(output, name, tag, files)


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("manifest", type=Path)
    cli.add_argument("--kit", type=Path, help="directory with bin/rattle-host, default from rattle-mac")
    cli.add_argument("--name", required=True, help="name to import in Python")
    cli.add_argument("-o", "--output", type=Path, required=True, help="wheel directory")
    args = cli.parse_args()
    try:
        kit = args.kit.resolve(strict=True) if args.kit else discover()[0]
        print(wheel(kit, args.manifest.resolve(strict=True), args.output, args.name))
    except (OSError, ValueError, SyntaxError, subprocess.CalledProcessError) as error:
        cli.exit(1, f"wheel: {error}\n")
