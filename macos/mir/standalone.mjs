// SPDX-License-Identifier: Apache-2.0
import { readFileSync } from 'node:fs';

// Keep the host and all its local imports inside the file. Encoding the
// payload also keeps program arguments and output out of script markup.
export function standalone(wasm, args) {
  const sources = {};
  for (const name of ['read', 'cfg', 'layout', 'program', 'wasm', 'host']) {
    const file = './' + name + '.mjs';
    sources[file] = readFileSync(new URL(file, import.meta.url), 'utf8');
  }
  const payload = JSON.stringify({ sources, args, wasm: Buffer.from(wasm).toString('base64') });
  return readFileSync(new URL('./standalone.html', import.meta.url), 'utf8')
    .replace('PAYLOAD_BASE64', Buffer.from(payload).toString('base64'));
}
