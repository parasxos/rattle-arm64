# SPDX-License-Identifier: Apache-2.0
"""Build a small wheel with no dependencies or installation hooks."""
import base64
import hashlib
from pathlib import Path
import tempfile
import zipfile


def write_wheel(output, name, platform, files, *, headers=(), licenses=(), description=""):
    output = Path(output)
    output.mkdir(parents=True, exist_ok=True)
    tag = "py3-none-" + platform
    stem = f"{name}-0.1.0"
    target = output / f"{stem}-{tag}.whl"
    info = stem + ".dist-info/"
    data = dict(files)
    # Only the bridge supplies license files. Leave standalone library wheels unchanged.
    metadata = [
        "Metadata-Version: 2.4" if licenses else "Metadata-Version: 2.1",
        f"Name: {name.replace('_', '-')}",
        "Version: 0.1.0",
        "Requires-Python: >=3.9",
        *headers,
    ]
    for document in licenses:
        metadata.append(f"License-File: {document.name}")
        data[info + "licenses/" + document.name] = (document.read_bytes(), 0o644)
    data[info + "METADATA"] = (("\n".join(metadata) + "\n\n" + description).encode(), 0o644)
    pure = "true" if platform == "any" else "false"
    data[info + "WHEEL"] = (
        f"Wheel-Version: 1.0\nGenerator: rattle-py\nRoot-Is-Purelib: {pure}\nTag: {tag}\n".encode(), 0o644)
    rows = []
    for path, (content, _) in sorted(data.items()):
        digest = base64.urlsafe_b64encode(hashlib.sha256(content).digest()).rstrip(b"=").decode()
        rows.append(f"{path},sha256={digest},{len(content)}\n")
    rows.append(info + "RECORD,,\n")
    data[info + "RECORD"] = ("".join(rows).encode(), 0o644)
    with tempfile.TemporaryDirectory(dir=output) as temp:
        file = Path(temp) / target.name
        with zipfile.ZipFile(file, "w") as archive:
            for path, (content, mode) in sorted(data.items()):
                entry = zipfile.ZipInfo(path)
                entry.create_system = 3
                entry.external_attr = (0o100000 | mode) << 16
                archive.writestr(entry, content, compress_type=zipfile.ZIP_DEFLATED)
        file.replace(target)
    return target
