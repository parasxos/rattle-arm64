#!/usr/bin/env python3
# SPDX-License-Identifier: Apache-2.0
"""Build a separate Swift package using just this plugin and an installed driver."""
from pathlib import Path
import shutil
import subprocess
import tempfile

HERE = Path(__file__).resolve().parent


def check():
    with tempfile.TemporaryDirectory(prefix="Rattle Swift ") as folder:
        root = Path(folder)
        shutil.copytree(HERE / 'Plugins', root / 'Plugins')
        shutil.copy2(HERE / 'Package.swift', root)
        client = root / 'Example'
        shutil.copytree(HERE / 'Example', client, ignore=shutil.ignore_patterns('.build', '.swiftpm'))
        cmd = ['swift', 'test', '-j', '2', '--package-path', client]
        subprocess.run(cmd, check=True)
        source = client / 'Guest/counter.rt'
        test = client / 'Tests/CounterTests/CounterTests.swift'
        source.write_text(source.read_text().replace('u32', 'u64'))
        stale = subprocess.run(cmd, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True)
        if not stale.returncode or not any('error:' in line and 'UInt32' in line and 'UInt64' in line
                                           for line in stale.stdout.splitlines()):
            raise SystemExit(stale.stdout + '\nExpected the old Swift caller to reject the new result')
        print('The old UInt32 caller rejected the new UInt64 result.')
        test.write_text(test.read_text().replace('UInt32', 'UInt64'))
        subprocess.run(cmd, check=True)
        print('The updated caller passed without a clean build.')


if __name__ == '__main__':
    check()
