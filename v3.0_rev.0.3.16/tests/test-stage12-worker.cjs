'use strict';
const fs = require('fs');
const vm = require('vm');
const path = require('path');
const { webcrypto } = require('crypto');
const { performance } = require('perf_hooks');
const root = path.resolve(__dirname, '../KRM/Backend');
const messages = [];
const context = {
  console, crypto: webcrypto, performance, TextEncoder, TextDecoder, ArrayBuffer,
  setTimeout, clearTimeout,
};
context.self = context;
context.postMessage = (m) => messages.push(m);
context.importScripts = (name) => {
  if (name !== 'stage12-engine.js') throw new Error('unexpected import ' + name);
  vm.runInContext(fs.readFileSync(path.join(root, name), 'utf8'), context, { filename: name });
};
vm.createContext(context);
vm.runInContext(fs.readFileSync(path.join(root, 'stage12-worker.js'), 'utf8'), context, { filename: 'stage12-worker.js' });
const data = {
  schema_version: 'krm-stage11-normalized-1.1',
  input_manifest: {
    input_id: 'worker-test', sample_rate: 44100, fft_size: 2048, hop_size: 512,
    window: 'hann', center_padding: 'none', frame_timestamp_convention: 'center',
    frequency_bin_convention: 'rfft', stage11_version: 'worker-test', channel_id: 0,
    resolution_id: 'worker-test', frame_count: 3, bin_count: 3,
    grid_complete: true, implicit_cell_state: 'S0',
  },
  cells: {
    '0,0': { state: 'S2', power: 0.01, delta_db: 14 },
    '0,1': { state: 'S2', power: 0.01, delta_db: 14 },
  },
};
(async () => {
  const serialized = JSON.stringify(data);
  const buffer = vm.runInContext(`new TextEncoder().encode(${JSON.stringify(serialized)}).buffer`, context);
  await context.onmessage({ data: { id: 1, op: 'load', buffer } });
  if (!messages[0]?.ok || messages[0].result.preview.active_cells !== 2) throw new Error('Worker load failed');
  await context.onmessage({ data: { id: 2, op: 'run', config: { s1_bridge_enabled: false } } });
  if (messages.length !== 2 || !messages[1].ok || messages[1].id !== 2) {
    throw new Error('Worker run failed: ' + JSON.stringify(messages[1]));
  }
  if (!messages[1].result.validation.cell_conservation) throw new Error('Worker conservation failure');
  console.log('PASS Stage12 Worker transferable load + run wrapper');
})().catch((err) => { console.error(err); process.exitCode = 1; });
