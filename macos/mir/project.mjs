// SPDX-License-Identifier: Apache-2.0
// Compile the same manifest the Mac driver uses, without reading a source checkout.
import { execFileSync } from 'node:child_process';
import { existsSync, mkdtempSync, readFileSync, realpathSync, rmSync } from 'node:fs';
import { tmpdir } from 'node:os';
import { dirname, join } from 'node:path';
import { kit, LIBRARY, libraryFiles, programFiles } from './build.mjs';

const manifest = `
import json, sys
from pathlib import Path
sys.path.insert(0, sys.argv[1])
import cross
try:
    print(json.dumps(cross.project(Path(sys.argv[2])), default=str))
except (OSError, ValueError) as error:
    sys.exit(str(error))
`;

export function projectFiles(source) {
  const prefix = kit();
  if (source.endsWith('.rt')) return programFiles(source, prefix);
  if (!source.endsWith('.crates')) throw Error('expected a .rt file or a .crates project');
  const python = join(prefix, 'tools/python3');
  const path = realpathSync(source);
  const units = JSON.parse(execFileSync(existsSync(python) ? python : 'python3',
    ['-IB', '-c', manifest, join(prefix, 'share/rattle/macos'), path], { encoding: 'utf8' }));
  const files = [];
  const scratch = mkdtempSync(join(tmpdir(), 'rattle-wasm-'));
  try {
    for (const [name, root, deps] of units) {
      const flags = ['--crate-name', name, '--target', 'aarch64-linux', '--library-crates', Object.keys(LIBRARY).join(',')];
      for (const dep of deps) {
        const standard = Object.hasOwn(LIBRARY, dep);
        const dir = standard ? join(prefix, 'lib') : scratch;
        flags.push('--interface', join(dir, dep + '.interface'), '--codegen-interface',
          join(dir, dep + (standard ? '.codegen-interface' : '.rtc')));
      }
      const run = (step, output, extra = []) => execFileSync(join(prefix, 'bin/rattle-host'),
        [step, ...flags, '--output', output, ...extra, root], { cwd: dirname(path), stdio: ['ignore', 'inherit', 'pipe'] });
      if (name !== units.at(-1)[0]) {
        run('interface', join(scratch, name + '.interface'), ['--codegen-output', join(scratch, name + '.rtc')]);
      }
      const output = join(scratch, name + '.mir');
      run('mir', output);
      files.push({ name, bytes: readFileSync(output) });
    }
    return { name: units.at(-1)[0], files: [...libraryFiles(prefix), ...files] };
  } finally {
    rmSync(scratch, { recursive: true, force: true });
  }
}
