# SPDX-License-Identifier: Apache-2.0
"""Install the checked helper as a local SwiftPM resource."""
import os
from pathlib import Path
import re
import subprocess
import sys
import tempfile


def build(driver, source, output):
    with tempfile.TemporaryDirectory(dir=output.parent) as tmp:
        guest = Path(tmp) / 'score'
        env = dict(os.environ, TMPDIR=tmp, RATTLE_PROOF_CACHE=str(Path(tmp) / 'proof-cache'))
        result = subprocess.run([driver, source, '--prove', '-o', guest], env=env,
                                stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True)
        if result.returncode or not any(line.startswith('Program MIR checked.')
                                         for line in result.stdout.splitlines()):
            print(result.stdout, file=sys.stderr)
            issue = re.search(r'^error: (.+)', result.stdout, re.M)
            at = re.search(r'score\.rt:(\d+):(\d+)', result.stdout)
            where = f'{source}:{at[1]}:{at[2]}' if at else str(source)
            print(f"{where}: error: {issue[1] if issue else 'Missing Rattle MIR verdict'}", file=sys.stderr)
            sys.exit(1)
        guest.replace(output)


if __name__ == '__main__':
    build(*map(Path, sys.argv[1:]))
