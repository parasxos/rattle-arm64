#!/usr/bin/env python3
# SPDX-License-Identifier: Apache-2.0
"""Check Stop and recovery in Safari with the staged editor and offline exports."""
from contextlib import closing
from functools import partial
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import threading
import time

WEB = Path(__file__).resolve().parent
sys.path.insert(0, str(WEB.parent / 'package/dev/live'))
from safari import Safari

LOOP = '''#![dialect(Rust)]
fn main() {
    println!("first");
    loop {}
}
'''
SWITCH = '''#![dialect(Rust)]
fn main() {
    if std::env::args().len() > 1 {
        loop {}
    }
    println!("ready");
}
'''
SECOND = '''#![dialect(Rust)]
fn main() { println!("second {}", 6 * 7); }
'''


class Check(Safari):
    def js(self, script, *args):
        return self.request('/execute/sync', {'script': script, 'args': args})

    def edit(self, field, value):
        self.js("""
            const field = document.getElementById(arguments[0]);
            field.value = arguments[1];
            field.dispatchEvent(new Event('input'));
        """, field, value)

    def expect(self, **expected):
        actual = self.js("""
            return Object.fromEntries(arguments[0].map(id => {
                const e = document.getElementById(id);
                return [id, e.matches('input, textarea') ? e.value : e.textContent];
            }));
        """, list(expected))
        if actual != expected:
            raise AssertionError((expected, actual))

    def stop(self, state_id, phase):
        # Observe real termination, not just a label change. Only this test
        # document sees the hook. Restore the method immediately after Stop.
        if not self.js("""
            const stop = document.getElementById('stop');
            const run = document.getElementById('run');
            if (document.getElementById(arguments[0]).textContent !== arguments[1] ||
                stop.disabled || !stop.getClientRects().length) return false;
            const terminate = Worker.prototype.terminate;
            let terminated = false;
            Worker.prototype.terminate = function() {
                terminate.call(this);
                terminated = true;
            };
            try { stop.click(); }
            finally { Worker.prototype.terminate = terminate; }
            return terminated && stop.disabled && !run.disabled;
        """, state_id, phase):
            raise AssertionError('Stop must terminate the worker and reenable Run')

    def local_only(self):
        if not self.js("""
            return location.protocol === 'file:' &&
                !performance.getEntriesByType('resource').some(r => /^https?:/.test(r.name));
        """):
            raise AssertionError('Expected a local file with no HTTP resources')

    def complete(self):
        self.click('#run')
        self.wait("!document.querySelector('#run').disabled")


def editor(browser, url):
    browser.open(url)
    browser.wait("!document.querySelector('#run').disabled")
    browser.js("""
        const example = document.getElementById('example');
        example.value = 'reverse';
        example.dispatchEvent(new Event('change'));
    """)
    browser.edit('sample', 'unsaved\n')
    browser.edit('source', LOOP)
    browser.click('#run')
    browser.wait("document.querySelector('#output').textContent || !document.querySelector('#run').disabled")
    browser.expect(state='Running', output='first\n')
    browser.stop('state', 'Running')
    browser.expect(state='Stopped', source=LOOP, sample='unsaved\n')
    browser.click('#run')
    browser.stop('state', 'Compiling')
    browser.expect(state='Stopped', source=LOOP, sample='unsaved\n')
    browser.edit('source', SECOND)
    browser.complete()
    browser.expect(state='Exit 0', output='second 42\n')
    print('Safari editor passed. Stopped the loop and the next compilation, then ran edited source.')


def offline(browser, folder):
    browser.open((folder / 'switch.html').as_uri())
    browser.edit('stdin', 'unsaved\n')
    browser.edit('args', '["loop"]')
    browser.click('#run')
    time.sleep(1)
    browser.stop('status', 'Running')
    browser.expect(status='Stopped', stdin='unsaved\n', args='["loop"]')
    browser.edit('args', '[]')
    browser.complete()
    browser.expect(status='Exit 0', stdout='ready\n', stdin='unsaved\n', error='')
    browser.local_only()
    browser.open((folder / 'second.html').as_uri())
    browser.complete()
    browser.expect(status='Exit 0', stdout='second 42\n', error='')
    browser.local_only()
    print('Safari exports passed. Kept stdin and arguments, reran, then ran the second file.')


def main(folder):
    site = folder / 'site'
    subprocess.run([sys.executable, WEB / 'editor-assets.py', site], check=True, stdout=subprocess.DEVNULL)
    for name in ['style.css', 'space-grotesk.woff2', 'rattle.svg']:
        shutil.copyfile(WEB / name, site / name)
    for name, source in [('switch', SWITCH), ('second', SECOND)]:
        path = folder / f'{name}.rt'
        path.write_text(source)
        subprocess.run(['node', WEB.parent / 'mir/rattle-wasm.mjs', path,
                        '--html', path.with_suffix('.html')], check=True)
    with closing(Check()) as browser:
        handler = partial(SimpleHTTPRequestHandler, directory=site)
        with ThreadingHTTPServer(('127.0.0.1', 0), handler) as server:
            thread = threading.Thread(target=server.serve_forever)
            thread.start()
            try:
                editor(browser, f'http://127.0.0.1:{server.server_port}/editor.html')
            finally:
                server.shutdown()
                thread.join()
        offline(browser, folder)


if __name__ == '__main__':
    with tempfile.TemporaryDirectory() as tmp:
        main(Path(tmp).resolve())
