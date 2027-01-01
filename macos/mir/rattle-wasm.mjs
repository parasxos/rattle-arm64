#!/usr/bin/env node
// SPDX-License-Identifier: Apache-2.0
import { existsSync, readFileSync, writeFileSync } from 'node:fs';
import { resolve } from 'node:path';
import { parseArgs } from 'node:util';
import { projectFiles } from './project.mjs';
import { compile } from './compile.mjs';
import { Host } from './host.mjs';
import { standalone } from './standalone.mjs';

const installed = process.env.RATTLE_MAC_WASM === '1';
const usage = (installed ? 'rattle-mac wasm --unproved' : 'node rattle-wasm.mjs') +
  ' INPUT.rt|PROJECT.crates [-o OUT.wasm] [--html PAGE.html] [--run] [--export NAME]... [-- ARGS...]';
const args = process.argv.slice(2);
const split = args.indexOf('--');
const guest = split < 0 ? [] : args.splice(split).slice(1);
try {
  const { values, positionals } = parseArgs({ args, allowPositionals: true, options: {
    output: { type:'string', short:'o' }, html: { type:'string' }, export: { type:'string', multiple:true },
    run: { type:'boolean' }, unproved: { type:'boolean' }, help: { type:'boolean', short:'h' },
  } });
  if (values.help) {
    console.log(usage + '\nRequires Node 20 or newer. This backend does not check proofs.');
    process.exit(0);
  }
  if (installed && !values.unproved) throw Error('WebAssembly has no proof. Add --unproved to select it.');
  if (positionals.length !== 1 || !(values.output || values.html || values.run)) throw Error(usage);
  const names = [positionals[0], values.output, values.html].filter(Boolean).map(file => resolve(file));
  if (new Set(names).size !== names.length) throw Error('Use distinct input, module and page names.');
  if ((values.run || values.html) && values.export && !values.export.includes('main')) {
    throw Error('Running the program or writing a page requires an exported main.');
  }
  if (installed && names.slice(1).some(file => existsSync(file))) throw Error('Choose new output files.');
  const { name, files } = projectFiles(positionals[0]);
  const { wasm } = compile(files, name, values.export);
  const write = installed ? { flag:'wx' } : {};
  if (values.html) writeFileSync(values.html, standalone(wasm, guest), write);
  if (values.output) writeFileSync(values.output, wasm, write);
  if (values.run) {
    let stdin = new Uint8Array();
    if (!process.stdin.isTTY) try { stdin = readFileSync(0); } catch (error) { if (error.code !== 'EAGAIN') throw error; }
    const host = new Host({ args:['program', ...guest], stdin, onOutput: (stream, data) => (stream ? process.stderr : process.stdout).write(data) });
    await host.load(wasm);
    const ended = host.call('main');
    if (ended.status === 'trap') { console.error('trap: ' + ended.reason); process.exitCode = 132; }
    else process.exitCode = ended.status || Number(ended.value ?? 0);
  }
} catch (error) {
  console.error(error.stderr ? String(error.stderr).trim() : 'rattle wasm: ' + error.message);
  process.exitCode = 1;
}
