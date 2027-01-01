// SPDX-License-Identifier: Apache-2.0
const fs = require('node:fs/promises');
const path = require('node:path');

async function discover(file, root) {
    if (file.endsWith('.crates')) return [file];
    if (!/\.(rt|antt)$/.test(file)) throw Error('Open a .rt, .antt or .crates file.');
    for (let dir = path.dirname(file); ; dir = path.dirname(dir)) {
        const manifests = (await fs.readdir(dir, {withFileTypes: true}))
            .filter(entry => entry.isFile() && entry.name.endsWith('.crates'))
            .map(entry => path.join(dir, entry.name));
        if (manifests.length) return manifests.sort();
        if (dir === root || dir === path.dirname(dir)) break;
    }
    if (file.endsWith('.rt')) return [file];
    throw Error('Open the project folder containing the .crates manifest.');
}

// The kit resolves paths before printing them. Keep VS Code's spelling of
// the workspace, e.g. /tmp/... when the compiler reports /private/tmp/....
async function diagnostics(stderr, input) {
    const dir = path.dirname(input);
    const canonical = await fs.realpath(dir);
    const errors = [];
    for (const block of stderr.split(/^error: /m).slice(1)) {
        const mark = block.match(/^\s*--> (.+):(\d+):(\d+)\s*$/m);
        if (!mark) continue;
        const file = path.resolve(canonical, mark[1]);
        const relative = path.relative(canonical, file);
        if (relative.startsWith('../')) continue;
        const goal = block.match(/^ *goal .+$/m);
        errors.push({
            file: path.join(dir, relative),
            line: Number(mark[2]) - 1, column: Number(mark[3]) - 1,
            message: block.split('\n')[0] + (goal ? '\n' + goal[0].trim() : '')
        });
    }
    return errors;
}

function testList(stdout) {
    return stdout.trim().split(/\r?\n/).map(line => {
        const test = line.match(/^([0-9a-f]{16}) (\S+)(?: (ignored|panics.*))?$/);
        if (!test) throw Error('Unexpected test list in Rattle output.');
        return {id: test[1], label: test[2], description: test[3] || ''};
    });
}

module.exports = {discover, diagnostics, testList};
