// SPDX-License-Identifier: Apache-2.0
// Invoked only by the isolated VS Code extension test host.
const assert = require('node:assert/strict');
const fs = require('node:fs');
const {stripVTControlCharacters} = require('node:util');
const path = require('node:path');
const vscode = require('vscode');
const {workspace, window, commands, languages} = vscode;

exports.run = async () => {
    const root = workspace.workspaceFolders[0].uri.fsPath;
    const log = line => fs.appendFileSync(path.join(root, '../host.log'), line + '\n');
    const run = name => commands.executeCommand('rattle.' + name);
    try {
        log('VS Code ' + vscode.version);
        assert.deepEqual(fs.readdirSync(root), []);
        assert.ok(workspace.isTrusted);
        const installed = vscode.extensions.getExtension('parasxos.rattle-arm64');
        assert.ok(installed);
        log(installed.extensionPath);
        await run('exercise');
        const main = window.activeTextEditor.document;
        assert.equal(main.languageId, 'rattle');
        const cursor = main.positionAt(main.getText().indexOf('answer()') + 1);
        const targets = await commands.executeCommand('vscode.executeDefinitionProvider', main.uri, cursor);
        assert.equal(targets.length, 1);
        const uri = targets[0].uri;
        assert.equal(path.basename(uri.fsPath), 'result.rt');
        assert.equal(targets[0].range.start.line, 2);
        log('Go to Definition ' + uri.fsPath);
        const editor = await window.showTextDocument(uri);
        assert.equal(await run('check'), false);
        const problems = languages.getDiagnostics(uri).filter(problem => problem.source === 'Rattle');
        assert.equal(problems.length, 1);
        log(problems[0].message);
        assert.match(problems[0].message, /result ≡ 42.*result = 43/);
        assert.equal(problems[0].range.start.line, 2);
        const doc = editor.document;
        const start = doc.positionAt(doc.getText().indexOf('43'));
        assert.ok(await editor.edit(edit => edit.replace(new vscode.Range(start, start.translate(0, 2)), '42')));
        assert.ok(await doc.save());
        await window.showTextDocument(uri);
        log('Saved implementation with original postcondition');
        assert.equal(await run('check'), true);
        assert.equal(languages.getDiagnostics(uri).length, 0);
        log('MIR accepted, diagnostics cleared');
        const select = setInterval(() => commands.executeCommand('workbench.action.acceptSelectedQuickOpenItem'), 500);
        try {
            const chosen = await run('test');
            assert.equal(chosen.name, 'app::exact_answer');
            assert.match(chosen.stdout, /1 passed, 0 failed, 0 ignored/);
            log(chosen.name + ' ' + chosen.stdout.trim());
        } finally {
            clearInterval(select);
        }
        await window.showTextDocument(uri);
        assert.equal(await run('debug'), true);
        const terminal = window.terminals.find(t => t.name === 'Rattle LLDB');
        assert.ok(terminal);
        assert.ok(await terminal.processId);
        log('Debug terminal launched');
        await new Promise(resolve => setTimeout(resolve, 2000));
        terminal.sendText('settings set interpreter.save-transcript true');
        terminal.sendText('bt');
        terminal.sendText('continue');
        // LLDB runs the inferior asynchronously at an interactive prompt.
        await new Promise(resolve => setTimeout(resolve, 2000));
        terminal.sendText('process status');
        terminal.sendText('session save ../../lldb.txt');
        terminal.sendText('quit');
        const transcript = path.join(root, '../lldb.txt');
        for (let i = 0; i < 50 && !fs.existsSync(transcript); i++) {
            await new Promise(resolve => setTimeout(resolve, 200));
        }
        const text = stripVTControlCharacters(fs.readFileSync(transcript, 'utf8'));
        assert.match(text, /stop reason = breakpoint/);
        assert.match(text, /program`main/);
        assert.match(text, /exited with status = 0/);
        log('LLDB stopped on breakpoint and continued to exit 0');
        assert.deepEqual(fs.readdirSync(root), [path.basename(path.dirname(path.dirname(uri.fsPath)))]);
        assert.equal(fs.existsSync(path.join(uri.fsPath, '../../.vscode')), false);
        log('PASS');
    } catch (error) {
        log(error.stack);
        throw error;
    }
};
