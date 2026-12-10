/* KRM Stage12 stateful Worker wrapper. Load beside stage12-engine.js. */
'use strict';
importScripts('stage12-engine.js');
let inputData = null;

function makePreview(data) {
  const m = data.input_manifest;
  const cells = [];
  const classCounts = { S0: 0, S1: 0, S2: 0, S3: 0 };
  let active = 0;
  for (const key in data.cells) {
    const rec = data.cells[key];
    if (classCounts[rec.state] !== undefined) classCounts[rec.state]++;
    if (rec.state === 'S2' || rec.state === 'S3') active++;
    const comma = key.indexOf(',');
    const f = Number(key.slice(0, comma));
    const b = Number(key.slice(comma + 1));
    if (f < 160 && b < 96) cells.push([f, b, rec.state]);
  }
  if ((data.schema_version || '').endsWith('1.1'))
    classCounts.S0 += Math.max(0, m.frame_count * m.bin_count - Object.keys(data.cells).length);
  return {
    schema_version: data.schema_version,
    input_manifest: m,
    class_counts: classCounts,
    frame_count: m.frame_count,
    bin_count: m.bin_count,
    channel_id: m.channel_id,
    sample_rate: m.sample_rate,
    active_cells: active,
    preview_cells: cells,
  };
}

self.onmessage = async (event) => {
  const msg = event.data || {};
  const id = msg.id;
  try {
    const api = self.KRM_STAGE12;
    let result;
    if (msg.op === 'load') {
      if (!(msg.buffer instanceof ArrayBuffer)) throw new Error('load requires a transferable ArrayBuffer');
      const json = new TextDecoder('utf-8', { fatal: true }).decode(msg.buffer);
      const parsed = JSON.parse(json);
      api.validateInput(parsed);
      inputData = parsed;
      result = { loaded: true, preview: makePreview(inputData) };
    } else {
      if (!inputData) throw new Error('No Stage11 input is loaded in Worker');
      if (msg.op === 'run') result = await api.run(inputData, msg.config || {});
      else if (msg.op === 'replay') result = await api.replay(inputData, msg.config || {});
      else if (msg.op === 'rollback') result = await api.rollback(inputData, msg.result, msg.target ?? null);
      else if (msg.op === 'clear') { inputData = null; result = { cleared: true }; }
      else throw new Error('Unknown Worker operation');
    }
    self.postMessage({ id, ok: true, result });
    // Do not retain a duplicate result in the Worker after structured-clone transfer.
    result = null;
  } catch (error) {
    self.postMessage({ id, ok: false, error: error && error.message ? error.message : String(error), stack: error && error.stack ? error.stack : '' });
  }
};
