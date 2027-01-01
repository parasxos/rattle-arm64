// SPDX-License-Identifier: Apache-2.0
// Load a staged editor through a loopback-only server in a new Chrome profile.
import { readFileSync, readdirSync } from 'node:fs';
import { join } from 'node:path';
import assert from 'node:assert/strict';
import { inBrowser } from '../mir/testing.mjs';

const folder = process.argv[2];
const pages = {};
for (const name of readdirSync(folder, {recursive: true})) {
  if (/^(editor[.](bin|css|html|json|mjs)|mir\/.+[.]mjs)$/.test(name))
    pages[name] = readFileSync(join(folder, name));
}
for (const name of ['style.css', 'rattle.svg', 'space-grotesk.woff2'])
  pages[name] = readFileSync(new URL(name, import.meta.url));

// This script is never added to the deployed page.
async function test() {
  const pick = id => document.getElementById(id);
  const input = pick('source'), original = input.value;
  async function trial(text) {
    input.value = text;
    input.dispatchEvent(new Event('input'));
    const cleared = !pick('output').textContent && !pick('tiles').children.length;
    pick('run').click();
    while (pick('run').disabled) await new Promise(resolve => setTimeout(resolve, 50));
    return {cleared, state: pick('state').textContent, text: pick('output').textContent,
            tiles: pick('tiles').children.length};
  }
  const results = [];
  for (const text of [original.replace('= 5;', '= 6;'), original.replace('tiles(side)', 'tiles(true)'),
                      original.replace('= 5;', '= ;'), original]) results.push(await trial(text));
  await fetch('/result', {method:'POST', body:JSON.stringify(results)});
}
pages['editor.html'] = pages['editor.html'] + '<script type="module">window.addEventListener("load", '
  + test.toString() + ');</script>';
const trials = await inBrowser(pages, 'editor.html', 160000);
assert.deepEqual(trials[0], {cleared:true, state:'Exit 0', text:'36\n', tiles:36});
for (const trial of trials.slice(1,3)) {
  assert.equal(trial.cleared, true);
  assert.equal(trial.state, 'Compile error');
  assert.match(trial.text, /error/i);
  assert.equal(trial.tiles, 0);
}
assert.notEqual(trials[1].text, trials[2].text);
assert.deepEqual(trials[3], {cleared:true, state:'Exit 0', text:'25\n', tiles:25});
console.log('Edited source, type error, syntax error and recovery passed in Chrome.');
