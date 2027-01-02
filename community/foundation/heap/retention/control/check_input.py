# SPDX-License-Identifier: Apache-2.0
# Compute Git tree ids without modifying the inputs or writing Git metadata.
from hashlib import sha1
from pathlib import Path
import os
import sys

def digest(kind, data):
    return sha1(kind + b' ' + str(len(data)).encode() + b'\0' + data).digest()

def tree(root):
    entries = {}
    for item in root.iterdir():
        name = os.fsencode(item.name)
        if item.is_symlink():
            mode = b'120000'
            h = digest(b'blob', os.fsencode(os.readlink(item)))
        elif item.is_dir():
            mode = b'40000'
            h = tree(item)
            if h == digest(b'tree', b''):
                continue
        else:
            mode = b'100755' if item.stat().st_mode & 0o111 else b'100644'
            data = item.read_bytes()
            if str(item) == 'source/rattle/library/heap/src/lib.rt':
                hook = Path('hook.rt').read_bytes()
                assert data.endswith(hook)
                data = data[:-len(hook)]
            h = digest(b'blob', data)
        entries[name + (b'/' if mode == b'40000' else b'')] = mode + b' ' + name + b'\0' + h
    return digest(b'tree', b''.join(entries[key] for key in sorted(entries)))

heap, mimalloc = {
    'dec31': ('c7196975b374ba01053c36744ff6d7d5b652098f', '1adc4503b0843d9fe0269bc6565e7af53363003c'),
    'v0.1.0': ('a27211f96c9040db0acf98668f7ed6818dcfa280', '8aa29f70a5b487c2d113f4d7bf4082c50e10bfce'),
}[sys.argv[1]]
for folder, expect in [('rattle/library','a6779cace0c44b12360ae27006bbfb4272f347d7'),
                       ('source/rattle/library/heap/src',heap),
                       ('source/rattle/library/third_party/mimalloc',mimalloc)]:
    actual = tree(Path(folder)).hex()
    print(folder, actual, 'OK' if actual == expect else 'MISMATCH')
    assert actual == expect
