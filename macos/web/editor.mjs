// SPDX-License-Identifier: Apache-2.0
import { assetsFrom } from './mir/front/session.mjs';

const get = id => document.getElementById(id);
const source = get('source'), output = get('output'), tiles = get('tiles');
const run = get('run'), stop = get('stop'), state = get('state');
let saved, running;

async function load(signal) {
  async function fetchAsset(url) {
    const response = await fetch(url, { signal });
    if (!response.ok) throw Error('Could not load ' + url + '. Reload and try again.');
    return response;
  }
  const manifest = await (await fetchAsset('editor.json')).json();
  if (signal.aborted) throw Error('Stopped');
  state.textContent = 'Loading ' + (manifest.bytes / 1000000).toFixed(1) + ' MB';
  const data = await (await fetchAsset('editor.bin?v=' + manifest.sha256)).arrayBuffer();
  const hash = new Uint8Array(await crypto.subtle.digest('SHA-256', data));
  if (Array.from(hash, b => b.toString(16).padStart(2, '0')).join('') !== manifest.sha256) {
    throw Error('The compiler download differs from its manifest. Reload and try again.');
  }
  const stream = new Blob([data]).stream().pipeThrough(new DecompressionStream('gzip'));
  const all = await new Response(stream).arrayBuffer();
  const files = new Map();
  let offset = 0;
  for (const [name, length] of manifest.files) {
    files.set(name, new Uint8Array(all.slice(offset, offset + length)));
    offset += length;
  }
  if (offset !== all.byteLength) throw Error('The compiler download is incomplete.');
  return assetsFrom(name => files.get(name));
}

function reset() {
  output.replaceChildren();
  output.classList.remove('count');
  tiles.replaceChildren();
  get('prompt').hidden = true;
}

function end(message) {
  running?.abort.abort();
  running?.worker?.terminate();
  clearTimeout(running?.timeout);
  running = null;
  run.disabled = false;
  stop.disabled = true;
  state.textContent = message;
}

// A small nonnegative output gets one tile per unit. Never predict an answer.
function draw(text) {
  if (!/^\d{1,3}\n?$/.test(text) || Number(text) > 256) return;
  const count = Number(text);
  output.classList.add('count');
  tiles.style.gridTemplateColumns = 'repeat(' + Math.max(1, Math.ceil(Math.sqrt(count))) + ',1fr)';
  for (let i = 0; i < count; ++i) tiles.append(document.createElement('i'));
}

run.onclick = async () => {
  if (running) return;
  const job = running = { abort: new AbortController() };
  reset();
  run.disabled = true;
  stop.disabled = false;
  state.textContent = saved ? 'Compiling' : 'Loading compiler';
  const code = source.value;
  const stdin = current === 'reverse' ? input.value : '';
  const files = current === 'folder' ? { 'words.txt':new TextEncoder().encode(input.value) } : {};
  let length = 0, errors = false;
  try {
    const assets = saved || await load(job.abort.signal);
    if (running !== job) return;
    saved = assets;
    state.textContent = 'Compiling';
    const worker = job.worker = new Worker(new URL('./mir/front/worker.mjs', import.meta.url), {type: 'module'});
    worker.onerror = event => {
      if (running !== job) return;
      output.textContent = event.message || 'The compiler worker did not load. Reload and try again.';
      end('Worker error');
    };
    worker.onmessage = ({ data }) => {
      if (running !== job) return;
      if (data.type === 'compiled' && data.kind === 'module') {
        state.textContent = 'Running';
      } else if (data.type === 'output') {
        errors ||= !!data.stream;
        output.append(data.text.slice(0, 65536 - length));
        length += data.text.length;
        if (length >= 65536) end('Output limit reached');
      } else if (data.type === 'ended') {
        if (!errors && !data.fault && data.status === 0) draw(output.textContent);
        end(data.fault || 'Exit ' + data.status);
      } else {
        output.textContent = data.text || 'The compiler could not build this source.';
        end(data.kind === 'refused' ? 'Unsupported' : 'Compile error');
      }
    };
    job.timeout = setTimeout(() => end('Stopped after 90 seconds'), 90000);
    worker.postMessage({type: 'assets', assets});
    worker.postMessage({type: 'run', source: code, input: stdin, files});
  } catch (error) {
    if (running !== job) return;
    output.textContent = error.message;
    end('Could not start');
  }
};

stop.onclick = () => end('Stopped');
source.oninput = () => { reset(); end('Edited'); };
source.onkeydown = event => {
  if ((event.ctrlKey || event.metaKey) && event.key === 'Enter') {
    event.preventDefault();
    run.click();
  }
};
get('save').onclick = () => {
  const link = document.createElement('a');
  link.href = URL.createObjectURL(new Blob([source.value], {type:'text/plain'}));
  link.download = 'app.rt';
  link.click();
  setTimeout(() => URL.revokeObjectURL(link.href), 5000);
};
run.disabled = get('save').disabled = false;

// Preserve each edit while switching examples. Nothing is sent to a server.
const examples = {
  tiles: [source.value, get('question').textContent],
  proof: [`#[total]
fn answer() -> u8
    ensures { result ≡ 42 }
{
    42
}

#[unconfined]
fn main() {
    println!("{}", answer());
}`, 'Change only the return value. What does the browser print? What would a checked build say?'],
  folder: [`#![dialect(Rust)]

fn main() {
    let words = std::fs::read_to_string("words.txt").unwrap();
    println!("{}", words.lines().count());
}`, 'Add a line to the in-memory file. How many lines does the program see?'],
  reverse: [`#![dialect(Rust)]

use std::io::Read;
fn main() {
    let mut text = String::new();
    std::io::stdin().read_to_string(&mut text).unwrap();
    for line in text.lines().rev() {
        println!("{line}");
    }
}`, 'Type a few lines below. The program reads standard input in order and prints the lines backwards.'],
  overflow: [`#![dialect(Rust)]

fn main() {
    let mut n = 250u8;
    for _ in 0..10 {
        println!("{n}");
        n += 1;
    }
}`, 'Watch the last number before the overflow. Change u8 to u16 and try again.'],
  ownership: [`#![dialect(Rust)]

fn size(text: String) -> usize {
    text.len()
}

fn main() {
    let word = String::from("once");
    let a = size(word);
    let b = size(word);
    println!("{}", a + b);
}`, 'The first call takes the string. Try cloning word in the first call to keep the second use valid.'],
};
const example = get('example'), input = get('sample');
let current = example.value;
const buffers = {folder:'apple\npear\nplum', reverse:'first\nsecond\nthird'};
example.onchange = () => {
  examples[current][0] = source.value;
  if (Object.hasOwn(buffers, current)) buffers[current] = input.value;
  current = example.value;
  const [code, question] = examples[current];
  source.value = code;
  get('question').textContent = question;
  get('aux').hidden = !Object.hasOwn(buffers, current);
  get('filename').textContent = current === 'folder' ? 'words.txt' : 'Standard input';
  input.value = buffers[current] ?? '';
  reset();
  end('Ready');
};
input.oninput = () => { reset(); end('Edited'); };
example.disabled = false;
// A link may select a bundled example. It never contains an editor buffer.
if (Object.hasOwn(examples, location.hash.slice(1))) {
  example.value = location.hash.slice(1);
  example.onchange();
}
