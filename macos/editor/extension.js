// SPDX-License-Identifier: Apache-2.0
const vscode = require('vscode');
const fs = require('node:fs/promises');
const {execFile} = require('node:child_process');
const {promisify} = require('node:util');
const path = require('node:path');
const os = require('node:os');
const {discover, diagnostics, testList} = require('./project');
const {workspace, window, Uri} = vscode;

function rootOf(file) {
    return workspace.getWorkspaceFolder(Uri.file(file))?.uri.fsPath || path.dirname(file);
}

async function definitions(document, position, token) {
    const range = document.getWordRangeAtPosition(position, /[A-Za-z_][A-Za-z0-9_]*/g);
    if (!range) return [];
    const name = document.getText(range);
    const file = document.fileName;
    const manifests = await discover(file, rootOf(file)).catch(() => [file]);
    const pattern = new vscode.RelativePattern(path.dirname(manifests[0]), '**/*.{rt,antt}');
    const matches = [];
    const files = await workspace.findFiles(pattern, '**/{.git,node_modules,target,build}/**', 500, token);
    for (const uri of files) {
        if (token.isCancellationRequested) break;
        const open = workspace.textDocuments.find(doc => doc.uri.toString() === uri.toString());
        const text = open ? open.getText() : (await fs.readFile(uri.fsPath, 'utf8'));
        const decl = uri.fsPath.endsWith('.rt')
            ? /^\s*(?:pub(?:\([^)]*\))?\s+)?(?:(?:unsafe|async)\s+)*(?:fn|struct|enum|trait|type|const|static)\s+(\w+)\b/
            : /^\s*(?:(?:abbrev|unfoldable|pub|data|record)\s+)*(\w+)\s*(?:\{[^}]*\}\s*)?:/;
        text.split('\n').forEach((line, number) => {
            const found = line.match(decl);
            if (found && found[1] === name) {
                matches.push(new vscode.Location(uri, new vscode.Position(number, found[0].lastIndexOf(name))));
            }
        });
    }
    return matches;
}

async function exercise(context) {
    const roots = workspace.workspaceFolders;
    if (!roots?.length) throw Error('Open a local folder for the exercise first.');
    const root = roots.length === 1 ? roots[0] : await window.showWorkspaceFolderPick();
    if (!root) return;
    const dir = await fs.mkdtemp(path.join(root.uri.fsPath, 'rattle-exercise-'));
    await fs.cp(context.asAbsolutePath('example'), dir, {recursive: true});
    await window.showTextDocument(Uri.file(path.join(dir, 'src/main.rt')));
}

async function publish(problems, input, stderr) {
    const entries = new Map();
    for (const {file, line, column, message} of await diagnostics(stderr, input)) {
        const diagnostic = new vscode.Diagnostic(new vscode.Range(line, column, line, column + 1), message);
        diagnostic.source = 'Rattle';
        if (!entries.has(file)) entries.set(file, []);
        entries.get(file).push(diagnostic);
    }
    for (const [file, errors] of entries) problems.set(Uri.file(file), errors);
    if (entries.size) await vscode.commands.executeCommand('workbench.actions.view.problems');
}

function requireSaved(root) {
    if (workspace.textDocuments.some(doc => doc.isDirty && doc.fileName.startsWith(root + path.sep)
        && /\.(rt|rs|antt|crates)$/.test(doc.fileName))) {
        throw Error('Save changed Rattle files before continuing.');
    }
}

async function run(action, problems, output) {
    const doc = window.activeTextEditor?.document;
    if (doc?.uri.scheme !== 'file') throw Error('Open a local Rattle project or source file.');
    const root = rootOf(doc.fileName);
    requireSaved(root);
    const inputs = await discover(doc.fileName, root);
    const input = inputs.length === 1 ? inputs[0] : await window.showQuickPick(inputs, {title: 'Rattle project'});
    if (!input) return;
    const cwd = path.dirname(input);
    const env = {...process.env, RATTLE_PROOF_JOBS: '1'};
    env.PATH = (env.PATH || '/usr/bin:/bin') + ':/opt/homebrew/bin';
    async function kit(...args) {
        output.appendLine('rattle-mac ' + args.join(' '));
        let result;
        try {
            result = await promisify(execFile)('rattle-mac', args, {cwd, env, maxBuffer: 8 * 1024 * 1024});
        } catch (error) {
            output.append(error.stdout || '');
            output.append(error.stderr || '');
            output.show(true);
            if (error.code === 'ENOENT') throw Error('Install rattle-mac from the Apple Silicon kit.');
            if (action !== 'test') await publish(problems, input, error.stderr || '');
            throw Error('Rattle failed. See Problems and the Rattle output.');
        }
        output.append(result.stdout);
        output.append(result.stderr);
        return result;
    }

    output.clear();
    if (action === 'test') {
        const list = testList((await kit('test', input, '--list')).stdout);
        const test = await window.showQuickPick(list, {title: 'Run one Rattle test without proof checking'});
        if (!test) return;
        requireSaved(root);
        const result = await kit('test', input, '--filter', test.id);
        output.show(true);
        return {name: test.label, stdout: result.stdout};
    }

    problems.clear();
    const dir = await fs.mkdtemp(path.join(os.tmpdir(), 'rattle-debug-'));
    const program = path.join(dir, 'program');
    let keep = false;
    try {
        const result = await kit(input, '--prove', '-o', program);
        if (!/^Program MIR checked\./m.test(result.stderr)) throw Error('Missing program MIR verdict.');
        if (action === 'debug') {
            const terminal = window.createTerminal({
                name: 'Rattle LLDB', cwd, shellPath: '/usr/bin/lldb',
                shellArgs: ['--no-lldbinit', '-o', 'breakpoint set --name main', '-o', 'run', program]
            });
            const listener = window.onDidCloseTerminal(closed => {
                if (closed === terminal) {
                    listener.dispose();
                    fs.rm(dir, {recursive: true, force: true}).catch(error => output.appendLine(error.message));
                }
            });
            keep = true;
            terminal.show();
        } else {
            window.showInformationMessage('Program MIR checked. The Mac executable is outside the proof.');
        }
        return true;
    } finally {
        if (!keep) await fs.rm(dir, {recursive: true, force: true});
    }
}

exports.activate = context => {
    const output = window.createOutputChannel('Rattle');
    const problems = vscode.languages.createDiagnosticCollection('rattle');
    context.subscriptions.push(output, problems, vscode.languages.registerDefinitionProvider(
        [{language: 'rattle', scheme: 'file'}, {language: 'rattle-antt', scheme: 'file'}],
        {provideDefinition: definitions}));
    let busy = false;
    for (const action of ['exercise', 'check', 'debug', 'test']) {
        context.subscriptions.push(vscode.commands.registerCommand('rattle.' + action, async () => {
            if (busy) return void window.showWarningMessage('A Rattle command is already running.');
            busy = true;
            try {
                if (!workspace.isTrusted) throw Error('Rattle requires a trusted workspace.');
                if (action === 'exercise') return await exercise(context);
                return await window.withProgress({
                    location: vscode.ProgressLocation.Notification, title: 'Rattle ' + action
                }, () => run(action, problems, output));
            } catch (error) {
                window.showErrorMessage(error.message);
                return false;
            } finally {
                busy = false;
            }
        }));
    }
};
