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
    worker.postMessage({type: 'run', source: code, input: ''});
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
