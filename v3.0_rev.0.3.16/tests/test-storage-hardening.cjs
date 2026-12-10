'use strict';
const fs = require('node:fs');
const vm = require('node:vm');
const assert = require('node:assert/strict');

const htmlPath = process.argv[2];
if (!htmlPath) throw new Error('Usage: node test-storage-hardening.cjs <standalone.html>');
const html = fs.readFileSync(htmlPath, 'utf8');
const start = html.indexOf('const KASF_OPFS=(()=>{');
assert(start >= 0, 'KASF_OPFS block missing');
const end = html.indexOf('\n})();', start);
assert(end > start, 'KASF_OPFS block end missing');
const source = html.slice(start, end + '\n})();'.length) + '\nthis.__KASF_OPFS = KASF_OPFS;';

class FakeFileHandle {
  constructor(name) { this.kind = 'file'; this.name = name; this.bytes = new Uint8Array(); }
  async getFile() { return new Blob([this.bytes]); }
  async createWritable({ keepExistingData = false } = {}) {
    let working = keepExistingData ? this.bytes.slice() : new Uint8Array();
    let cursor = 0;
    let closed = false;
    const write = async (input) => {
      if (closed) throw new Error('writer closed');
      let bytes;
      if (input instanceof Blob) bytes = new Uint8Array(await input.arrayBuffer());
      else if (typeof input === 'string') bytes = new TextEncoder().encode(input);
      else if (input instanceof Uint8Array) bytes = input;
      else if (input instanceof ArrayBuffer) bytes = new Uint8Array(input);
      else throw new TypeError('unsupported fake write type');
      const end = cursor + bytes.byteLength;
      if (end > working.byteLength) {
        const expanded = new Uint8Array(end);
        expanded.set(working);
        working = expanded;
      }
      working.set(bytes, cursor);
      cursor = end;
    };
    const thisHandle = this;
    return {
      write,
      async seek(position) { cursor = position; },
      async truncate(size) {
        const next = new Uint8Array(size);
        next.set(working.subarray(0, Math.min(size, working.length)));
        working = next;
        if (cursor > size) cursor = size;
      },
      async close() { if (closed) throw new Error('already closed'); closed = true; if (thisHandle.failNextClose) { thisHandle.failNextClose = false; throw new Error('simulated close failure'); } thisHandle.bytes = working; },
      async abort() { closed = true; }
    };
  }
}
class FakeDirectoryHandle {
  constructor(name = '') { this.kind = 'directory'; this.name = name; this.children = new Map(); }
  async getDirectoryHandle(name, { create = false } = {}) {
    let item = this.children.get(name);
    if (!item && create) { item = new FakeDirectoryHandle(name); this.children.set(name, item); }
    if (!item || item.kind !== 'directory') { const error = new Error('Not found'); error.name = 'NotFoundError'; throw error; }
    return item;
  }
  async getFileHandle(name, { create = false } = {}) {
    let item = this.children.get(name);
    if (!item && create) { item = new FakeFileHandle(name); this.children.set(name, item); }
    if (!item || item.kind !== 'file') { const error = new Error('Not found'); error.name = 'NotFoundError'; throw error; }
    return item;
  }
  async removeEntry(name, { recursive = false } = {}) {
    const item = this.children.get(name);
    if (!item) { const error = new Error('Not found'); error.name = 'NotFoundError'; throw error; }
    if (item.kind === 'directory' && item.children.size && !recursive) throw new Error('Directory not empty');
    this.children.delete(name);
  }
}
function makeApi(root = new FakeDirectoryHandle('root')) {
  const navigator = { storage: {
    async getDirectory() { return root; },
    async estimate() { return { usage: 0, quota: 1024 * 1024 * 1024 }; },
    async persist() { return true; },
    async persisted() { return true; }
  }};
  const context = { navigator, console, TextEncoder, TextDecoder, Blob, Uint8Array, DataView, JSON, Math, Date, Error, Map, Set, Number, Array, String, BigInt };
  vm.runInNewContext(source, context, { timeout: 2000 });
  return { api: context.__KASF_OPFS, root };
}
function makeHeader() {
  const bytes = new Uint8Array(32);
  const view = new DataView(bytes.buffer);
  view.setUint32(0, 0x4653414b, true);
  view.setUint32(4, 1, true);
  view.setBigUint64(8, 2n, true);
  view.setBigUint64(16, 1000n, true);
  view.setFloat64(24, 0.01, true);
  return bytes;
}
async function overwriteFile(handle, bytes) {
  const writer = await handle.createWritable({ keepExistingData: false });
  await writer.write(bytes);
  await writer.close();
}
async function makeKcpFrom(meta, payload) {
  const enc = new TextEncoder();
  const json = enc.encode(JSON.stringify(meta));
  const head = new Uint8Array(12);
  const view = new DataView(head.buffer);
  head.set([0x4b, 0x43, 0x50, 0x31]);
  view.setUint32(4, 1, true);
  view.setUint32(8, json.length, true);
  return new Blob([head, json, payload]);
}

(async () => {
  // 1) Initial checkpoint and one committed chunk.
  const { api, root } = makeApi();
  const store = await api.open();
  assert.equal(await store.readMeta(), null);
  const dataName = await store.reset(makeHeader());
  assert.equal(dataName, 'active.a.kasf');
  let meta = await store.writeMeta({
    sourceFingerprint: { size: 10, sampleCRC: 'test' }, planKey: 'plan-1', configKey: 'cfg-1',
    nextChunk: 0, committedBytes: 32, previousTail: null, records: [], chunkStats: [],
    reports: [], mraReports: [], completed: false
  });
  const chunk1 = new Uint8Array([1, 2, 3, 4, 5]);
  const end1 = await store.append(chunk1);
  meta = await store.writeMeta({
    ...meta, nextChunk: 1, committedBytes: end1,
    records: [{ chunkIndex: 0, offset: 32, length: chunk1.length, crc32c: api.crc32c(chunk1) }],
    chunkStats: [{ chunk: 1 }]
  });
  assert.equal(meta.nextChunk, 1);
  assert.equal(await store.verify(meta), true);

  // 2) The original incident class (124 claimed vs 32 records) must be rejected.
  await assert.rejects(() => store.writeMeta({ ...meta, nextChunk: 124 }), /チャンク数不一致/);
  assert.equal((await store.readMeta()).nextChunk, 1, 'rejected metadata must not replace last good checkpoint');
  await assert.rejects(() => store.writeMeta({ ...meta, oversizedDiagnostic: 'x'.repeat(8 * 1024 * 1024) }), /8MiB上限/);

  // On-disk journal claiming 124 while actually containing 32 valid records
  // (with a recomputed, valid metadata CRC) must be rejected and fall back.
  const incidentRoot = new FakeDirectoryHandle('incident-root');
  const { api: incidentApi } = makeApi(incidentRoot);
  const incidentStore = await incidentApi.open();
  await incidentStore.reset(makeHeader());
  let incidentMeta = await incidentStore.writeMeta({planKey:'incident',configKey:'incident',nextChunk:0,committedBytes:32,records:[],chunkStats:[],completed:false});
  const incidentRecords = [];
  let incidentEnd = 32;
  const incidentStats = [];
  for (let i = 0; i < 32; i++) {
    const incidentChunk = new Uint8Array([i & 255, (i + 1) & 255, (i + 2) & 255]);
    const offset = incidentEnd;
    incidentEnd = await incidentStore.append(incidentChunk);
    incidentRecords.push({chunkIndex:i,offset,length:incidentChunk.length,crc32c:incidentApi.crc32c(incidentChunk)});
    incidentStats.push({chunk:i+1});
  }
  incidentMeta = await incidentStore.writeMeta({...incidentMeta,nextChunk:32,committedBytes:incidentEnd,records:incidentRecords,chunkStats:incidentStats});
  const incidentDir = await incidentRoot.getDirectoryHandle('KASF_Rev099');
  const incidentJournal = await incidentDir.getFileHandle('checkpoint.a.json');
  const forged = {...incidentMeta,nextChunk:124}; delete forged.metaCRC32C;
  forged.metaCRC32C = incidentApi.crc32c(new TextEncoder().encode(JSON.stringify(forged)));
  await overwriteFile(incidentJournal,new TextEncoder().encode(JSON.stringify(forged)));
  const incidentReload = await incidentApi.open();
  const incidentFallback = await incidentReload.readMeta();
  assert.equal(incidentFallback.nextChunk,0,'124/32 mismatch must fall back to previous checkpoint');
  assert.equal(await incidentReload.verify(incidentFallback),true);

  // 3) A torn/uncommitted tail must not be exported and is safely truncated only after a valid checkpoint is selected.
  const chunk2 = new Uint8Array([9, 8, 7]);
  await store.append(chunk2); // Deliberately do not commit metadata for this chunk.
  const kcp = await store.exportKcp(meta);
  assert.equal(kcp.size, 12 + new TextEncoder().encode(JSON.stringify(meta)).length + meta.committedBytes);

  // 4) Newest journal corruption falls back to the previous valid journal.
  // The latest valid generation is checkpoint.a.json (generation 2); damage that slot.
  const kasfDir = await root.getDirectoryHandle('KASF_Rev099');
  const latestSlot = await kasfDir.getFileHandle('checkpoint.a.json');
  await overwriteFile(latestSlot, new TextEncoder().encode('{"broken":'));
  const { api: reopenApi } = makeApi(root);
  const reopened = await reopenApi.open();
  const fallback = await reopened.readMeta();
  assert.equal(fallback.nextChunk, 0, 'fallback should select generation 1 (empty checkpoint) if generation 2 is corrupt');
  await reopened.recover(fallback);
  assert.equal((await reopened.getFile()).size, fallback.committedBytes);

  // 5) KCP import is validated before replacing the active checkpoint; valid import round-trip.
  const { api: importApi, root: importRoot } = makeApi();
  const importStore = await importApi.open();
  const imported = await importStore.importKcp(kcp);
  assert.equal(imported.nextChunk, 1);
  assert.equal(await importStore.verify(imported), true);
  assert.equal((await importStore.getFile()).size, imported.committedBytes);

  // Corrupt the chunk payload but keep the KCP container otherwise intact.
  const kcpHead = new Uint8Array(await kcp.slice(0, 12).arrayBuffer());
  const jsonLength = new DataView(kcpHead.buffer).getUint32(8, true);
  const payloadStart = 12 + jsonLength;
  const payloadBytes = new Uint8Array(await kcp.slice(payloadStart).arrayBuffer());
  payloadBytes[32] ^= 0xff;
  const damagedKcp = new Blob([kcp.slice(0, payloadStart), payloadBytes]);
  const beforeFailedImport = await importStore.readMeta();
  await assert.rejects(() => importStore.importKcp(damagedKcp), /CRC32C/);
  assert.equal((await importStore.readMeta()).generation, beforeFailedImport.generation, 'failed import must leave the current checkpoint intact');
  assert.equal(await importStore.verify(beforeFailedImport), true);

  // 6) Metadata count mismatch is rejected even if its own metadata CRC is recomputed.
  const malformed = { ...imported, nextChunk: 124 };
  delete malformed.metaCRC32C;
  malformed.metaCRC32C = importApi.crc32c(new TextEncoder().encode(JSON.stringify(malformed)));
  const payload = await importStore.getFile();
  const badCountKcp = await makeKcpFrom(malformed, payload.slice(0, malformed.committedBytes));
  await assert.rejects(() => importStore.importKcp(badCountKcp), /チャンク数不一致/);
  assert.equal((await importStore.readMeta()).generation, beforeFailedImport.generation);

  // 7) Starting a fresh run stages into the inactive data slot; old checkpoint remains valid until new commit.
  const oldMeta = await importStore.readMeta();
  const oldDataName = oldMeta.dataFile;
  const newSlot = await importStore.reset(makeHeader());
  assert.notEqual(newSlot, oldDataName);
  const { api: verifyOldApi } = makeApi(importRoot);
  assert.equal(await verifyOldApi.open().then(s => s.verify(oldMeta)), true, 'old checkpoint data remains readable while staged header is uncommitted');


  // 7) A metadata-slot close failure must leave the previous committed journal usable.
  const { api: failureApi, root: failureRoot } = makeApi();
  const failureStore = await failureApi.open();
  await failureStore.reset(makeHeader());
  let failureMeta = await failureStore.writeMeta({ planKey:'f', configKey:'f', nextChunk:0, committedBytes:32, records:[], chunkStats:[], completed:false });
  const failureChunk1 = new Uint8Array([21, 22, 23]);
  let failureBytes = await failureStore.append(failureChunk1);
  failureMeta = await failureStore.writeMeta({ ...failureMeta, nextChunk:1, committedBytes:failureBytes,
    records:[{chunkIndex:0,offset:32,length:failureChunk1.length,crc32c:failureApi.crc32c(failureChunk1)}], chunkStats:[{chunk:1}] });
  const failureChunk2 = new Uint8Array([31, 32, 33]);
  failureBytes = await failureStore.append(failureChunk2);
  const failingJournal = await (await failureRoot.getDirectoryHandle('KASF_Rev099')).getFileHandle('checkpoint.b.json');
  failingJournal.failNextClose = true; // Generation 3 targets slot B; writer aborts without replacing gen 1.
  await assert.rejects(() => failureStore.writeMeta({ ...failureMeta, nextChunk:2, committedBytes:failureBytes,
    records:[...failureMeta.records,{chunkIndex:1,offset:failureMeta.committedBytes,length:failureChunk2.length,crc32c:failureApi.crc32c(failureChunk2)}], chunkStats:[...failureMeta.chunkStats,{chunk:2}] }), /simulated close failure/);
  const failureReopened = await failureApi.open();
  const lastGood = await failureReopened.readMeta();
  assert.equal(lastGood.nextChunk,1);
  await failureReopened.recover(lastGood);
  assert.equal((await failureReopened.getFile()).size,lastGood.committedBytes);

  // 8) Corrupt data in the newest generation: the older checkpoint remains recoverable.
  const { api: dataCorruptApi, root: dataCorruptRoot } = makeApi();
  const dataCorruptStore = await dataCorruptApi.open();
  await dataCorruptStore.reset(makeHeader());
  let dataMeta0 = await dataCorruptStore.writeMeta({planKey:'d',configKey:'d',nextChunk:0,committedBytes:32,records:[],chunkStats:[],completed:false});
  const d1 = new Uint8Array([41,42,43]);
  let d1End = await dataCorruptStore.append(d1);
  const dataMeta1 = await dataCorruptStore.writeMeta({...dataMeta0,nextChunk:1,committedBytes:d1End,records:[{chunkIndex:0,offset:32,length:3,crc32c:dataCorruptApi.crc32c(d1)}],chunkStats:[{chunk:1}]});
  const d2 = new Uint8Array([51,52,53]);
  let d2End = await dataCorruptStore.append(d2);
  const dataMeta2 = await dataCorruptStore.writeMeta({...dataMeta1,nextChunk:2,committedBytes:d2End,records:[...dataMeta1.records,{chunkIndex:1,offset:dataMeta1.committedBytes,length:3,crc32c:dataCorruptApi.crc32c(d2)}],chunkStats:[...dataMeta1.chunkStats,{chunk:2}]});
  const dataDir = await dataCorruptRoot.getDirectoryHandle('KASF_Rev099');
  const dataHandle = await dataDir.getFileHandle(dataMeta2.dataFile);
  const corruptedFile = new Uint8Array(await (await dataHandle.getFile()).arrayBuffer());
  corruptedFile[dataMeta1.committedBytes] ^= 0xff;
  await overwriteFile(dataHandle, corruptedFile);
  const dataReopened = await dataCorruptApi.open();
  const dataFallback = await dataReopened.readMeta();
  assert.equal(dataFallback.nextChunk,1,'corrupt newest chunk must fall back to previous committed generation');
  await dataReopened.recover(dataFallback);
  assert.equal((await dataReopened.getFile()).size,dataFallback.committedBytes);

  // 9) Legacy KCP1 metadata (without dataFile/metaCRC32C/chunkIndex) remains importable;
  // any uncommitted trailing bytes are discarded rather than becoming committed data.
  const legacyMeta = { ...imported, records: imported.records.map(({ offset, length, crc32c }) => ({ offset, length, crc32c })) };
  delete legacyMeta.dataFile;
  delete legacyMeta.metaCRC32C;
  const extraTail = new Uint8Array([0xde, 0xad, 0xbe, 0xef]);
  const legacyKcp = await makeKcpFrom(legacyMeta, new Blob([payload.slice(0, legacyMeta.committedBytes), extraTail]));
  const { api: legacyApi, root: legacyRoot } = makeApi();
  const legacyStore = await legacyApi.open();
  const legacyImported = await legacyStore.importKcp(legacyKcp);
  assert.equal(legacyImported.nextChunk, 1);
  assert.equal(legacyImported.dataFile, 'active.a.kasf');
  assert.equal((await legacyStore.getFile()).size, legacyImported.committedBytes, 'legacy KCP uncommitted tail must not be imported');
  assert.equal(await legacyStore.verify(legacyImported), true);

  // A validated external KCP can recover an orphaned store by staging into the other free bank.
  const recoverOrphanRoot = new FakeDirectoryHandle('recover-orphan-root');
  const recoverOrphanDir = await recoverOrphanRoot.getDirectoryHandle('KASF_Rev099', { create: true });
  const preservedOrphan = await recoverOrphanDir.getFileHandle('active.a.kasf', { create: true });
  await overwriteFile(preservedOrphan, new Uint8Array([0x4b, 0x41, 0x53, 0x46, 1, 2, 3]));
  const { api: recoverOrphanApi } = makeApi(recoverOrphanRoot);
  const recoverOrphanStore = await recoverOrphanApi.open();
  const restoredOverOrphan = await recoverOrphanStore.importKcp(legacyKcp);
  assert.equal(restoredOverOrphan.dataFile, 'active.b.kasf');
  assert.equal((await preservedOrphan.getFile()).size, 7, 'orphaned original data must remain untouched');
  assert.equal(await recoverOrphanStore.verify(restoredOverOrphan), true);

  // 10) Never treat orphaned data files as an empty/new store when both journal slots are missing.
  const orphanRoot = new FakeDirectoryHandle('orphan-root');
  const orphanDir = await orphanRoot.getDirectoryHandle('KASF_Rev099', { create: true });
  const orphanData = await orphanDir.getFileHandle('active.a.kasf', { create: true });
  await overwriteFile(orphanData, makeHeader());
  const { api: orphanApi } = makeApi(orphanRoot);
  const orphanStore = await orphanApi.open();
  await assert.rejects(() => orphanStore.readMeta(), error => error?.name === 'KASF_STORAGE_ORPHANED');

  // 11) Raw RAM budget is persisted for diagnostics; actual chunk boundaries govern resume compatibility.
  assert.match(html, /memoryBudgetMiB:memoryEstimate\.budgetMiB/);
  assert.match(html, /memoryScratchMiB:memoryEstimate\.scratchMiB/);
  assert.match(html, /let planKey=JSON\.stringify\(\{size:plan\.size,hop:plan\.hop,sampleCount:plan\.sampleCount,totalFrames:plan\.totalFrames,targetRate:plan\.targetRate,sourceRate:plan\.sourceRate,frameMs:plan\.frameMs,channels:ctx\.numberOfChannels,effectiveSpan,chunks:/);
  const planSection=html.slice(html.indexOf('let planKey=JSON.stringify('), html.indexOf('const configKey=', html.indexOf('let planKey=JSON.stringify(')));
  assert.doesNotMatch(planSection, /memoryBudgetMiB|memoryScratchMiB/);
  assert.match(html, /restoreStoredPlan\(resumeMeta\.planKey,plan,ctx\.numberOfChannels\)/);
  assert.match(html, /savedPlanString!==planKey/);
  assert.match(html, /resumeMeta\.nextChunk<=plan\.chunks\.length/);
  assert.match(html, /MAX_META_BYTES=8\*1024\*1024/);
  assert.match(html, /function withKASFStorageLock\(task\)/);
  assert.match(html, /KASF_Rev099-exclusive/);
  assert.match(html, /function saveBlobSafely\(blob,filename,description\)/);
  assert.match(html, /保存後読み戻しCRC32C不一致/);
  assert.match(html, /読み戻し内容が一致しません/);
  assert.match(html, /pendingDownloadUrls/);
  assert.match(html, /diskRecords\.length/);
  assert.match(html, /完成処理後の全チャンクCRC32C検証/);

  console.log('PASS: count guard; forged 124/32 journal rejection; metadata CRC; chunk CRC; streaming validation; previous-journal fallback; torn-tail recovery; write-failure safety; orphan protection and safe KCP recovery; KCP import/export; legacy KCP1 compatibility; 8MiB metadata boundary; inactive-bank reset; RAM-plan provenance');
})().catch(error => { console.error(error); process.exit(1); });
