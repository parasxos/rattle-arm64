// SPDX-License-Identifier: Apache-2.0
// Offline checks: node macos/editor/test/project.js
const assert = require('node:assert/strict');
const fs = require('node:fs/promises');
const os = require('node:os');
const path = require('node:path');
const {discover, diagnostics, testList} = require('../project');

async function check(root) {
    const top = path.join(root, 'outside.crates');
    const dir = path.join(root, 'project space');
    const src = path.join(dir, 'src');
    const main = path.join(src, 'main.rt');
    const proof = path.join(dir, 'proofs', 'Lib.antt');
    const a = path.join(dir, 'a.crates');
    const b = path.join(dir, 'b.crates');
    await fs.mkdir(src, {recursive: true});
    await fs.mkdir(path.dirname(proof));
    await fs.writeFile(top, '');
    assert.deepEqual(await discover(main, dir), [main]);
    await assert.rejects(discover(proof, dir), /manifest/);
    await fs.writeFile(b, '');
    assert.deepEqual(await discover(proof, root), [b]);
    await fs.writeFile(a, '');
    assert.deepEqual(await discover(main, root), [a, b]);
    assert.deepEqual(await discover(b, root), [b]);
    const file = await fs.realpath(src);
    const errors = await diagnostics([
        'error: false promise', ' --> ' + file + '/main.rt:3:4',
        '    goal returns, line 6 : result ≡ 42',
        'error: bad proof', ' --> proofs/Lib.antt:7:8',
        'error: outside the project', ' --> ../other.rt:1:1',
        'error: no location'
    ].join('\n'), a);
    assert.deepEqual(errors, [
        {file: main, line: 2, column: 3, message: 'false promise\ngoal returns, line 6 : result ≡ 42'},
        {file: proof, line: 6, column: 7, message: 'bad proof'}
    ]);
    const tests = testList('0123456789abcdef app::a ignored\nabcdef0123456789 app::ab panics 41\n');
    assert.equal(tests[0].description, 'ignored');
    assert.equal(tests[1].id, 'abcdef0123456789');
    assert.throws(() => testList('ab app::a'), /Unexpected/);
    console.log('PASS project discovery, compiler locations and test IDs');
}

(async () => {
    const root = await fs.mkdtemp(path.join(os.tmpdir(), 'editor-'));
    try {
        await check(root);
    } finally {
        await fs.rm(root, {recursive: true, force: true});
    }
})();
