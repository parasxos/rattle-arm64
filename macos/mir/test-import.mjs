// SPDX-License-Identifier: Apache-2.0
// Exercise the offline page's host with no ambient files or environment.
import assert from 'node:assert/strict';
import { join } from 'node:path';
import { programFiles } from './build.mjs';
import { compile } from './compile.mjs';
import { Host, Trap } from './host.mjs';
import { here } from './testing.mjs';

const encode = text => new TextEncoder().encode(text);
const { name, files } = programFiles(join(here, 'fixtures/guest-input.rt'));
const { wasm } = compile(files, name);
const input = encode('sample');
const path = 'data/words.txt';
const options = { stdin:encode('good'), args:['program', 'demo'], env:{TEAM:'Rattle'}, readOnly:true };
const host = new Host({ ...options, files:{ [path]:input } });
await host.load(wasm);
const result = host.call('main');
assert.equal(result.status, 0);
assert.equal(Number(result.value), 0);
assert.equal(host.text(0), 'Rattle 6 4 4\n');
assert.deepEqual(input, encode('sample'));
assert.deepEqual([...host.files.keys()], [path]);

const addr = host.map(64);
host.bytes.set(encode(path+'\0'), Number(addr));
assert.equal(host.syscall('unlinkat', [-100n, addr, 0n]), -30n);
assert.equal(host.syscall('open', [addr, 0o1000n]), -30n);
assert.deepEqual(host.files.get(path), input);
const end = host.bytes.length;
for (const read of [() => host.slice(-1, 1), () => host.slice(1, -1), () => host.slice(end, 1),
                    () => host.path(end), () => host.path(1n << 48n)]) {
  assert.throws(read, e => e instanceof Trap && e.reason === 'memory fault');
}
host.bytes[end-1] = 65;
assert.throws(() => host.path(end-1), /unterminated path/);
const empty = new Host(options);
await empty.load(wasm);
assert.equal(empty.call('main').reason, 'abort');
assert.match(empty.text(1), /No such file/);
console.log('Read-only inputs, argument, environment, streams, heap, host bounds and missing-file panic passed.');
