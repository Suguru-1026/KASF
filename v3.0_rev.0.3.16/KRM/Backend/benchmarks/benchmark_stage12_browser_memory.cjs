'use strict';
const { webcrypto } = require('node:crypto');
if (!global.crypto) Object.defineProperty(global, 'crypto', { value: webcrypto, configurable: true });
global.window = global;
const enginePath = process.argv[2];
const selectedCase = process.argv[3] || 'both';
if (!enginePath) throw new Error('usage: node benchmark_stage12_browser_memory.cjs /path/to/stage12-engine.js [contiguous|fragmented|both]');
if (!['contiguous', 'fragmented', 'both'].includes(selectedCase)) throw new Error('case must be contiguous, fragmented, or both');
require(require('node:path').resolve(enginePath));
const K = global.KRM_STAGE12;
if (!K) throw new Error('Stage12 engine API not found');
async function runCase(name, frames, bins, activeFrameStep) {
  const cells = {};
  for (let f = 0; f < frames; f += activeFrameStep) {
    for (let b = 0; b < bins; b++) cells[`${f},${b}`] = { state: 'S2', power: 1e-3, local_floor_power: 1e-4, delta_db: 10 };
  }
  const input = {
    schema_version: 'krm-stage11-normalized-1.0',
    input_manifest: { input_id: `stage12-memory-${name}`, sample_rate: 44100, fft_size: 2048, hop_size: 512, window: 'hann', center_padding: 'centered', frame_timestamp_convention: 'center', frequency_bin_convention: 'rfft', stage11_version: 'synthetic-benchmark', channel_id: 0, resolution_id: 'stft-2048-512', frame_count: frames, bin_count: bins },
    cells
  };
  const activeCells = Object.keys(cells).length;
  const started = Date.now();
  const result = await K.run(input);
  return { name, active_cells: activeCells, output_regions: result.validation.active_region_count, elapsed_ms: Date.now() - started, max_rss_kib: process.resourceUsage().maxRSS, cell_conservation: result.validation.cell_conservation };
}
(async () => {
  const results = [];
  if (selectedCase === 'contiguous' || selectedCase === 'both') results.push(await runCase('contiguous-single-region', 3000, 50, 1));
  if (selectedCase === 'fragmented' || selectedCase === 'both') results.push(await runCase('fragmented-3000-regions', 6000, 50, 2));
  const out = { engine_version: K.VERSION, runtime: process.version, platform: process.platform, arch: process.arch, note: 'Synthetic benchmark only. maxRSS is process high-water mark; run each case in a fresh process for isolated measurements.', results };
  process.stdout.write(JSON.stringify(out, null, 2) + '\n');
})().catch(err => { console.error(err); process.exitCode = 1; });
