// SPDX-License-Identifier: Apache-2.0
// Render one item of the whole program written by --keep-mir.
import { readFileSync } from 'node:fs';
import { inspect } from 'node:util';
import { Items } from '../mir/read.mjs';

const [path, name] = process.argv.slice(2);
try {
  const items = new Items([{ whole: true, bytes: readFileSync(path) }]);
  const fn = items.function(items.named(name)).value;
  const render = value => inspect(value, {depth: null, maxArrayLength: null,
    maxStringLength: null, breakLength: 96, compact: 2, colors: false});
  console.log(render(fn.parameters) + ' -> ' + render(fn.result));
  for (const statement of fn.body) console.log(render(statement));
} catch (error) {
  console.error(error.message);
  process.exitCode = 1;
}
