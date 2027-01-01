#!/usr/bin/env python3
# SPDX-License-Identifier: Apache-2.0
"""Compile a trusted .crates library and bridge byte filters to Swift."""
import os
from pathlib import Path
import re
import subprocess
import sys
import tempfile

TYPES = {f'{u}int{bits}_t': f'{u.upper()}Int{bits}'
         for u in ('', 'u') for bits in (8, 16, 32, 64)}
IDENT = r'[a-zA-Z][a-zA-Z0-9_]*'
LOADER = '''
import Foundation
import Darwin

// Keep the runtime and all function addresses alive until process exit.
private enum RattleGuest {
    nonisolated(unsafe) static let image: UnsafeMutableRawPointer = {
        guard let url = Bundle.module.url(forResource: "libguest", withExtension: "dylib"),
              let image = dlopen(url.path, RTLD_LOCAL | RTLD_NOW) else {
            fatalError("Cannot load libguest.dylib from the module bundle")
        }
        return image
    }()
    static func symbol(_ name: String) -> UnsafeMutableRawPointer {
        guard let address = dlsym(image, name) else {
            fatalError("Missing Rattle adapter " + name)
        }
        return address
    }
}
'''


def bindings(header):
    # Parse only the direct C declarations produced by staticlib. Let Clang
    # construct the by-value record so Swift never assumes a C struct layout.
    swift, c, symbols, records = [LOADER], ['#include "guest.h"'], [], {}
    for fields, name in re.findall(r'typedef struct \{ ([^{}]+) \} (' + IDENT + ');', header):
        record = []
        for field in fields.split('; '):
            kind, key = field.rstrip(';').split()
            if kind not in TYPES or not re.fullmatch(IDENT, key):
                raise ValueError(f'{name} needs plain fixed-width integer fields')
            record.append((kind, key))
        records[name] = record
        args = ', '.join(f'{key}: {TYPES[kind]}' for kind, key in record)
        swift.append(f'public struct {name} {{')
        swift.extend(f'    public let {key}: {TYPES[kind]}' for kind, key in record)
        swift.append(f'    public init({args}) {{')
        swift.extend(f'        self.{key} = {key}' for _, key in record)
        swift.append('    }\n}')
    for line in header.splitlines():
        if not line.endswith(');'):
            continue
        decl = re.fullmatch(rf'(\w+) ({IDENT})\(const uint8_t \*({IDENT}), '
                            rf'size_t \3_length, ({IDENT}) {IDENT}\);', line)
        if not decl or decl[1] not in TYPES or decl[4] not in records:
            raise ValueError(f'expected a byte slice, a C record and an integer result, got {line}')
        result, name, _, record = decl.groups()
        fields = records[record]
        symbol = 'rattle_swift_' + name
        symbols.append(symbol)
        params = ', '.join(f'{kind} v{i}' for i, (kind, _) in enumerate(fields))
        values = ', '.join(f'.{key} = v{i}' for i, (_, key) in enumerate(fields))
        c.append(f'{result} {symbol}(const uint8_t *data, size_t n, {params}) {{\n'
                 f'    return {name}(data, n, ({record}){{{values}}});\n}}')
        types = ', '.join(TYPES[kind] for kind, _ in fields)
        args = ', '.join('record.' + key for _, key in fields)
        swift.append(f'''
public func {name}(_ bytes: [UInt8], _ record: {record}) -> {TYPES[result]} {{
    typealias Adapter = @convention(c) (UnsafePointer<UInt8>, UInt, {types}) -> {TYPES[result]}
    let call = unsafeBitCast(RattleGuest.symbol("{symbol}"), to: Adapter.self)
    // An empty Rattle slice still requires a valid address.
    return (bytes.isEmpty ? [0] : bytes).withUnsafeBufferPointer {{
        call($0.baseAddress!, UInt(bytes.count), {args})
    }}
}}
''')
    if not symbols:
        raise ValueError('no byte filters found')
    return '\n'.join(swift), '\n'.join(c), symbols


def generate(driver, guest, out):
    if any(p.is_symlink() or not p.is_file() for p in guest.iterdir()):
        raise ValueError('keep all Guest sources in one folder without links')
    with tempfile.TemporaryDirectory(dir=out) as temporary:
        work = Path(temporary).resolve()
        os.environ['TMPDIR'] = str(work)
        kit = work / 'archive'
        subprocess.run([driver, 'staticlib', guest / 'app.crates', '--name', 'guest',
                        '--unproved', '-o', kit], check=True)
        swift, c, symbols = bindings((kit / 'guest.h').read_text())
        flags = (kit / 'link-flags').read_text().split()
        bridge = kit / 'bridge.c'
        bridge.write_text(c + '\n')
        lib = 'libguest.dylib'
        subprocess.run(['/usr/bin/xcrun', 'clang', '-arch', 'arm64', '-mmacosx-version-min=26.0',
                        '-dynamiclib', '-Wall', '-Werror', bridge, '-Xlinker', '-force_load',
                        '-Xlinker', kit / 'libguest.a', *flags, '-install_name', '@rpath/' + lib,
                        *(f'-Wl,-exported_symbol,_{name}' for name in symbols),
                        '-o', work / lib], check=True)
        (work / 'Guest.swift').write_text(swift)
        for filename in [lib, 'Guest.swift']:
            (work / filename).replace(out / filename)


if __name__ == '__main__':
    try:
        generate(*map(Path, sys.argv[1:]))
    except (OSError, ValueError, subprocess.CalledProcessError) as exc:
        sys.exit(f'RattleUnproved: {exc}')
