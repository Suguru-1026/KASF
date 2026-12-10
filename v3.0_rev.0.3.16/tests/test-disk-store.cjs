'use strict';
const fs = require('node:fs');
const vm = require('node:vm');
const assert = require('node:assert/strict');
const htmlPath = process.argv[2];
if (!htmlPath) throw new Error('Usage: node test-disk-store.cjs <html-file>');
const source = fs.readFileSync(htmlPath, 'utf8');

function extractBlock(source, startText, endText) {
  const start = source.indexOf(startText);
  assert.notEqual(start, -1, `missing ${startText}`);
  const end = source.indexOf(endText, start);
  assert.notEqual(end, -1, `missing ${endText}`);
  return source.slice(start, end);
}
const commonSource = extractBlock(source, 'const KASF_STORAGE_COMMON=(()=>{', '\n\nconst KASF_DISK_STORE=');
const diskSource = extractBlock(source, 'const KASF_DISK_STORE=(()=>{', '\n\n/* KASF Evolution');

class FakeFileHandle {
  constructor(name) { this.name = name; this.bytes = new Uint8Array(); }
  async getFile() { return new Blob([this.bytes]); }
  async createWritable(options = {}) {
    const initial = options.keepExistingData ? this.bytes.slice() : new Uint8Array();
    let bytes = initial, position = 0, closed = false;
    const self = this;
    return {
      async write(value) {
        let chunk;
        if (typeof value === 'string') chunk = new TextEncoder().encode(value);
        else if (value instanceof Blob) chunk = new Uint8Array(await value.arrayBuffer());
        else if (value instanceof Uint8Array) chunk = value;
        else if (ArrayBuffer.isView(value)) chunk = new Uint8Array(value.buffer, value.byteOffset, value.byteLength);
        else if (value instanceof ArrayBuffer) chunk = new Uint8Array(value);
        else throw new TypeError('unsupported fake write type');
        const next = new Uint8Array(Math.max(bytes.length, position + chunk.length));
        next.set(bytes); next.set(chunk, position); bytes = next; position += chunk.length;
      },
      async seek(offset) { position = offset; },
      async truncate(size) { const next = new Uint8Array(size); next.set(bytes.subarray(0, size)); bytes = next; },
      async close() { if (closed) return; self.bytes = bytes; closed = true; },
      async abort() { closed = true; }
    };
  }
}
class FakeDirectoryHandle {
  constructor(name) { this.name = name; this.files = new Map(); this.directories = new Map(); }
  async getDirectoryHandle(name, options = {}) {
    if (!this.directories.has(name)) {
      if (!options.create) { const e = new Error('missing directory'); e.name = 'NotFoundError'; throw e; }
      this.directories.set(name, new FakeDirectoryHandle(name));
    }
    return this.directories.get(name);
  }
  async getFileHandle(name, options = {}) {
    if (!this.files.has(name)) {
      if (!options.create) { const e = new Error('missing file'); e.name = 'NotFoundError'; throw e; }
      this.files.set(name, new FakeFileHandle(name));
    }
    return this.files.get(name);
  }
  async removeEntry(name, options = {}) {
    if (this.files.delete(name)) return;
    if (this.directories.has(name)) { this.directories.delete(name); return; }
    const e = new Error('missing entry'); e.name = 'NotFoundError'; throw e;
  }
  async *entries() {
    for (const [name, handle] of this.directories) yield [name, handle];
    for (const [name, handle] of this.files) yield [name, handle];
  }
}
class FakeRoot extends FakeDirectoryHandle {
  constructor(name) { super(name); }
  async queryPermission() { return 'granted'; }
  async requestPermission() { return 'granted'; }
}

function makeStore(root) {
  const context = {
    TextEncoder, TextDecoder, Uint8Array, ArrayBuffer, DataView, Blob,
    Number, Math, JSON, Date, Error, String, Promise, Map, Set,
    window: {isSecureContext: true, showDirectoryPicker: async () => root},
    console
  };
  vm.createContext(context);
  vm.runInContext(`const KASF_KCP_MAX_METADATA_BYTES=8*1024*1024;\n${commonSource}\n${diskSource}\n;globalThis.diskStore=KASF_DISK_STORE;globalThis.common=KASF_STORAGE_COMMON;`, context);
  return {store: context.diskStore, common: context.common};
}
function header() {
  const h = new Uint8Array(32); h.set([0x4b, 0x41, 0x53, 0x46]);
  const v = new DataView(h.buffer); v.setUint32(4, 1, true); v.setBigUint64(8, 2n, true); v.setBigUint64(16, 4n, true); v.setFloat64(24, 0.01, true); return h;
}
function clone(obj) { return JSON.parse(JSON.stringify(obj)); }

(async () => {
  const root = new FakeRoot('disk-A');
  const {store, common} = makeStore(root);
  await store.chooseDirectory();
  const disk = await store.open();
  const h = header();
  await disk.reset(h);
  const base = {sourceFingerprint:{name:'test.wav',size:4,lastModified:1,sampleCRC:'abcd'},planKey:{chunks:[]},configKey:'{}',nextChunk:0,committedBytes:32,previousTail:null,records:[],chunkStats:[],reports:[],mraReports:[],lastRev08:null,completed:false};
  const first = await disk.writeMeta(base);
  assert.equal(first.generation, 1);
  assert.equal(await disk.verify(first), true);

  const chunk = new Uint8Array([3,1,4,1,5,9]);
  await disk.append(chunk);
  const record = {chunkIndex:0,offset:32,length:chunk.length,crc32c:common.crc32c(chunk)};
  const second = await disk.writeMeta({...base,nextChunk:1,committedBytes:32+chunk.length,records:[record]});
  assert.equal(second.generation, 2);
  assert.equal(await disk.verify(second), true);
  assert.ok(Number.isSafeInteger(second.metaCRC32C), 'physical metadata must have CRC32C');

  // Export must be verified and produce the portable KCP1 envelope.
  const kcp = await disk.exportKcp(second);
  const head = new Uint8Array(await kcp.slice(0,12).arrayBuffer());
  assert.equal(String.fromCharCode(...head.slice(0,4)), 'KCP1');

  // Simulate a browser/tab restart: a fresh store instance must recover its
  // append cursor from the committed journal, then continue at the next chunk.
  const restartRoot = new FakeRoot('disk-restart');
  const {store:restartStore, common:restartCommon} = makeStore(restartRoot);
  await restartStore.chooseDirectory();
  const firstSession = await restartStore.open();
  await firstSession.reset(h);
  const restartBase = {...base, sourceFingerprint:{...base.sourceFingerprint,name:'restart.wav'}};
  const restartInitial = await firstSession.writeMeta(restartBase);
  const restartChunk0 = new Uint8Array([11,22,33,44]);
  await firstSession.append(restartChunk0);
  const restartRecord0 = {chunkIndex:0,offset:32,length:restartChunk0.length,crc32c:restartCommon.crc32c(restartChunk0)};
  const restartCommitted = await firstSession.writeMeta({...restartBase,nextChunk:1,committedBytes:32+restartChunk0.length,records:[restartRecord0]});

  // New JS store instance over the same directory handle models a reload.
  const {store:reopenedStore, common:reopenedCommon} = makeStore(restartRoot);
  await reopenedStore.chooseDirectory();
  const reopened = await reopenedStore.open();
  const recovered = await reopened.readMeta({verifyPayload:true});
  assert.equal(recovered.generation,restartCommitted.generation);
  assert.equal(recovered.nextChunk,1);
  const restartChunk1 = new Uint8Array([55,66,77]);
  await reopened.append(restartChunk1);
  const restartRecord1 = {chunkIndex:1,offset:32+restartChunk0.length,length:restartChunk1.length,crc32c:reopenedCommon.crc32c(restartChunk1)};
  const resumedMeta = await reopened.writeMeta({...restartBase,nextChunk:2,committedBytes:32+restartChunk0.length+restartChunk1.length,records:[restartRecord0,restartRecord1]});
  assert.equal(resumedMeta.nextChunk,2);
  assert.equal(await reopened.verify(resumedMeta),true);
  const resumedDir = restartRoot.directories.get('KASF_Rev099');
  assert.ok(resumedDir.files.has('chunk-00000000.bin'));
  assert.ok(resumedDir.files.has('chunk-00000001.bin'),'resumed append must not overwrite chunk 0');

  // A damaged newest payload must fall back to the older valid journal.
  const dir = root.directories.get('KASF_Rev099');
  const chunkHandle = await dir.getFileHandle('chunk-00000000.bin');
  chunkHandle.bytes[0] ^= 0xff;
  const fallback = await disk.readMeta({verifyPayload:true});
  assert.equal(fallback.generation, 1, 'must fall back to previous valid journal');
  assert.equal(fallback.nextChunk, 0);
  assert.equal(dir.files.has('chunk-00000000.bin'), false, 'uncommitted damaged tail must be cleaned after fallback');

  // Restore a KCP into a separate physical folder and rebuild the completed KASF.
  const root2 = new FakeRoot('disk-B');
  const {store:store2} = makeStore(root2);
  await store2.chooseDirectory();
  const disk2 = await store2.open();
  const restored = await disk2.importKcp(kcp);
  assert.equal(restored.nextChunk, 1);
  assert.equal(await disk2.verify(restored), true);
  const rebuilt = await disk2.getFile();
  assert.equal(rebuilt.size, 32 + chunk.length);
  const rebuiltBytes = new Uint8Array(await rebuilt.arrayBuffer());
  assert.deepEqual(Array.from(rebuiltBytes.slice(32)), Array.from(chunk));

  // A damaged active.kasf is rebuilt from the still-valid header/chunk set.
  const rebuiltDir = root2.directories.get('KASF_Rev099');
  const activeHandle = await rebuiltDir.getFileHandle('active.kasf');
  activeHandle.bytes[32] ^= 0x40;
  const repaired = await disk2.getFile();
  const repairedBytes = new Uint8Array(await repaired.arrayBuffer());
  assert.deepEqual(Array.from(repairedBytes.slice(32)), Array.from(chunk),
    'active.kasf must be reconstructed from verified checkpoint chunks');

  // Committing completion verifies the active file before chunk cleanup.
  const completed = await disk2.writeMeta({...restored, completed:true});
  assert.equal(completed.completed, true);
  assert.equal(await disk2.verify(completed), true);
  assert.equal(rebuiltDir.files.has('chunk-00000000.bin'), false,
    'verified completed output may clean intermediate chunks');

  // Once completed chunks have been safely removed, corrupting the sole active
  // payload must make KCP export fail rather than export damaged bytes.
  activeHandle.bytes[33] ^= 0x20;
  await assert.rejects(() => disk2.exportKcp(completed), /KCP書き出しを拒否/);

  // Orphaned data is never silently treated as a fresh store.
  const root3 = new FakeRoot('disk-C');
  const {store:store3} = makeStore(root3);
  await store3.chooseDirectory();
  const dir3 = await root3.getDirectoryHandle('KASF_Rev099', {create:false});
  await dir3.getFileHandle('header.bin', {create:true});
  const disk3 = await store3.open();
  await assert.rejects(() => disk3.readMeta({verifyPayload:true}), e => e.name === 'KASF_STORAGE_ORPHANED');

  // Legacy v2 physical-disk journals are standalone JSON files and may exceed
  // the 8 MiB limit used by OPFS / portable KCP1 envelopes. They may also lack
  // the later-added metaCRC32C field.
  const root4 = new FakeRoot('disk-Legacy-Large');
  const {store:store4, common:common4} = makeStore(root4);
  await store4.chooseDirectory();
  const disk4 = await store4.open();
  await disk4.reset(header());
  const legacyChunk = new Uint8Array([9,8,7,6,5,4,3,2]);
  await disk4.append(legacyChunk);
  const legacyRecord = {chunkIndex:0,offset:32,length:legacyChunk.length,crc32c:common4.crc32c(legacyChunk)};
  const legacyLarge = {
    format:'KASF-KCP-1', generation:270,
    sourceFingerprint:{name:'legacy-v2.wav',size:100,lastModified:1,sampleCRC:'legacy-crc'},
    planKey:JSON.stringify({size:221,hop:110,sampleCount:4,totalFrames:1,targetRate:44100,sourceRate:44100,frameMs:5,channels:2,effectiveSpan:0.75,chunks:[[0,1,0,1]]}),
    configKey:JSON.stringify({quality:'extreme',tceMode:'C',frameMs:5,experimentMode:'jars',detailEnabled:true,kaseEnabled:true}),
    nextChunk:1,committedBytes:32+legacyChunk.length,previousTail:null,
    records:[legacyRecord],chunkStats:[],reports:[],mraReports:[],lastRev08:null,
    completed:false,updatedAt:'2026-11-21T14:44:20.652Z',
    largeLegacyReport:'x'.repeat(9*1024*1024)
  };
  assert.ok(!('metaCRC32C' in legacyLarge), 'legacy fixture intentionally has no metadata CRC');
  const legacyHandle = await root4.directories.get('KASF_Rev099').getFileHandle('checkpoint.a.json',{create:true});
  legacyHandle.bytes = new TextEncoder().encode(JSON.stringify(legacyLarge));
  assert.ok(legacyHandle.bytes.length > 8*1024*1024, 'fixture must exceed the KCP1/OPFS metadata cap');
  const legacyRestored = await disk4.readMeta({verifyPayload:true});
  assert.equal(legacyRestored.generation,270);
  assert.equal(legacyRestored.nextChunk,1);
  assert.equal(legacyRestored.configKey,legacyLarge.configKey);
  assert.ok(!('metaCRC32C' in legacyRestored), 'legacy metadata without metaCRC32C must remain readable');
  await assert.rejects(() => store4.deleteEntries(['chunk-00000000.bin']), /checkpoint\.a\.jsonから参照/);

  // New physical-disk checkpoints must also continue growing beyond 8 MiB.
  const extended = await disk4.writeMeta({...legacyRestored,largeLegacyReport:'y'.repeat(9*1024*1024)});
  assert.equal(extended.generation,271);
  const extendedJournalHandle = await root4.directories.get('KASF_Rev099').getFileHandle('checkpoint.b.json');
  const extendedJournal = await extendedJournalHandle.getFile();
  assert.ok(extendedJournal.size > 8*1024*1024);
  const extendedReadback = await disk4.readMeta({verifyPayload:true});
  assert.equal(extendedReadback.generation,271);
  assert.ok(extendedReadback.metaCRC32C != null, 'new metadata continues to carry CRC32C');
  await assert.rejects(() => disk4.exportKcp(extendedReadback), /8MiB上限/,
    'portable KCP1 keeps its explicit metadata size cap');

  console.log('PASS: physical disk folder reset/append/journal, fresh-instance restart + append continuation, legacy >8 MiB journal restore, no-CRC legacy metadata, metadata CRC, A/B fallback, dependency-safe delete, KCP cap, reconstruction, and orphan protection');
})().catch(error => { console.error(error); process.exitCode = 1; });
