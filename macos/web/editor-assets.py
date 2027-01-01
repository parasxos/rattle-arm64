#!/usr/bin/env python3
# SPDX-License-Identifier: Apache-2.0
"""Pack a built browser compiler, or stage the pinned editor for Pages."""
import argparse
import gzip
import hashlib
import json
from pathlib import Path
import re
import shutil
import subprocess
from zipfile import ZipFile, ZipInfo, ZIP_DEFLATED

WEB = Path(__file__).resolve().parent
ROOT = WEB.parents[1]
MODULES = "host compile program read wasm layout cfg front/drive front/session front/worker".split()
FILES = ["editor.html", "editor.css", "editor.mjs", "editor.json", "editor.bin", "editor-notices.zip"]
MAX = 25_000_000


def digest(data):
    return hashlib.sha256(data).hexdigest()


def pack(folder, kit):
    # Ask the compiler itself for its exact in-memory input order.
    names = json.loads(subprocess.check_output([
        'node', '--input-type=module', '-e',
        "import { ASSETS } from './front/session.mjs'; console.log(JSON.stringify(ASSETS))"
    ], cwd=WEB.parent / "mir"))
    files = []
    data = bytearray()
    for name in names:
        path = folder / name if name == 'front.wasm' else folder / "library" / name
        payload = path.read_bytes()
        files.append([name, len(payload)])
        data.extend(payload)
    if not data.startswith(b"\0asm"):
        raise ValueError("Missing WebAssembly header")
    binary = gzip.compress(data, compresslevel=9, mtime=0)
    notices = WEB / "editor-notices.zip"
    tracked = subprocess.check_output(['git', 'ls-files', 'rattle'], cwd=ROOT, text=True)
    with ZipFile(notices, 'w') as archive:
        for name in ["LICENSE", "NOTICE", *tracked.splitlines()]:
            path = ROOT / name
            if re.match(r"^((UN)?LICEN[SC]E|COPYRIGHT|COPYING|AUTHORS|NOTICE)", path.name):
                archive.writestr(ZipInfo(name), path.read_bytes(), compress_type=ZIP_DEFLATED)
    if len(binary) + notices.stat().st_size > MAX:
        raise ValueError(f"Check deployment size before publishing {len(binary)} bytes")
    (WEB / 'editor.bin').write_bytes(binary)
    manifest = {
        'source': subprocess.check_output(['git', 'rev-parse', 'HEAD'], cwd=ROOT, text=True).strip(),
        'kit_source': (kit / 'SOURCE').read_text().strip(),
        'host_sha256': digest((kit / 'bin/rattle-host').read_bytes()),
        'notices_sha256': digest(notices.read_bytes()),
        'bytes': len(binary), 'sha256': digest(binary), 'files': files,
    }
    (WEB / 'editor.json').write_text(json.dumps(manifest, indent=2) + '\n')


def stage(folder):
    manifest = json.loads((WEB / 'editor.json').read_text())
    binary = (WEB / 'editor.bin').read_bytes()
    notices = (WEB / 'editor-notices.zip').read_bytes()
    if (len(binary) + len(notices) > MAX or len(binary) != manifest['bytes']
            or digest(binary) != manifest['sha256'] or digest(notices) != manifest['notices_sha256']):
        raise ValueError("Editor assets differ from their manifest")
    payload = gzip.decompress(binary)
    if not payload.startswith(b"\0asm") or sum(n for _, n in manifest['files']) != len(payload):
        raise ValueError("Incomplete compiler")
    for name in [*FILES, *(f"mir/{name}.mjs" for name in MODULES)]:
        path = folder / name
        source = WEB.parent / name if name.startswith('mir/') else WEB / name
        path.parent.mkdir(parents=True, exist_ok=True)
        if path.resolve() != source.resolve():
            shutil.copyfile(source, path)
        print(name)


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("folder", type=Path, help="Site output, or compiler build folder with --pack")
    parser.add_argument("--pack", type=Path, metavar="KIT", help="Regenerate pinned assets with this kit")
    args = parser.parse_args()
    if args.pack:
        pack(args.folder, args.pack)
    else:
        stage(args.folder)
