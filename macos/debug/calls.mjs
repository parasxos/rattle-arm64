// SPDX-License-Identifier: Apache-2.0
// Recover the direct calls before optimization, including repeated calls.
import { readFileSync } from 'node:fs';
import { Items } from '../mir/read.mjs';

const items = new Items([{whole: true, bytes: readFileSync(process.argv[2])}]);

function* calls(body) {
  for (const statement of body) {
    const [op, , ref] = statement;
    switch (op) {
      case 'call':
        if (ref[0] === 'function') {
          const name = items.functions.get(ref[1])?.name;
          if (name?.startsWith('app::')) yield name;
        }
        break;
      case 'cond': yield* calls(statement[2]); yield* calls(statement[3]); break;
      case 'switch':
        for (const arm of statement[2]) yield* calls(arm.body);
        yield* calls(statement[3]);
        break;
      case 'withstorage': case 'withwitness': case 'block': case 'loop':
        yield* calls(statement.at(-1));
    }
  }
}

const edges = {};
for (const {name} of items.functions.values()) {
  if (/^app::[A-Za-z_]\w*$/.test(name))
    edges[name] = [...calls(items.function(items.named(name)).value.body)];
}
console.log(JSON.stringify(edges));
