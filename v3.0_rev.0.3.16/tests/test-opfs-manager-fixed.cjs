const fs = require('fs');
const vm = require('vm');
const assert = require('assert/strict');
const html = fs.readFileSync(process.argv[2], 'utf8');
const start = html.indexOf('const KASF_OPFS=(()=>{');
assert(start >= 0, 'KASF_OPFS block missing');
const end = html.indexOf('\n})();', start);
assert(end > start, 'KASF_OPFS block end missing');
const src = html.slice(start, end + '\n})();'.length) + '\nthis.__opfs = KASF_OPFS;';

class FakeFileHandle {
  constructor(name, size, contents = '') { this.kind = 'file'; this.name = name; this.size = size; this.contents = contents; }
  async getFile() { return { size: this.size, text: async () => this.contents }; }
}
class FakeDirectoryHandle {
  constructor(name = '') { this.kind = 'directory'; this.name = name; this.children = new Map(); this.entriesCalls = 0; }
  async *entries() {
    this.entriesCalls++;
    const e = new Error('It was determined that certain files are unsafe for access within a Web application, or that too many calls are being made on file resources.');
    e.name = 'SecurityError'; throw e;
  }
  async getDirectoryHandle(name, opts = {}) {
    let item = this.children.get(name);
    if (!item && opts.create) { item = new FakeDirectoryHandle(name); this.children.set(name, item); }
    if (!item || item.kind !== 'directory') { const e = new Error('Not found'); e.name = 'NotFoundError'; throw e; }
    return item;
  }
  async getFileHandle(name, opts = {}) {
    let item = this.children.get(name);
    if (!item && opts.create) { item = new FakeFileHandle(name, 0); this.children.set(name, item); }
    if (!item || item.kind !== 'file') { const e = new Error('Not found'); e.name = 'NotFoundError'; throw e; }
    return item;
  }
  async removeEntry(name, opts = {}) {
    const item = this.children.get(name);
    if (!item) { const e = new Error('Not found'); e.name = 'NotFoundError'; throw e; }
    if (item.kind === 'directory' && item.children.size && !opts.recursive) { const e = new Error('Directory not empty'); e.name = 'InvalidModificationError'; throw e; }
    this.children.delete(name);
  }
}
(async () => {
  const root = new FakeDirectoryHandle('root');
  const kasf = new FakeDirectoryHandle('KASF_Rev099');
  kasf.children.set('active.kasf', new FakeFileHandle('active.kasf', 2048));
  kasf.children.set('active.a.kasf', new FakeFileHandle('active.a.kasf', 128));
  kasf.children.set('active.b.kasf', new FakeFileHandle('active.b.kasf', 256));
  kasf.children.set('checkpoint.a.json', new FakeFileHandle('checkpoint.a.json', 512, JSON.stringify({format:'KASF-KCP-1',generation:1,dataFile:'active.kasf'})));
  kasf.children.set('checkpoint.b.json', new FakeFileHandle('checkpoint.b.json', 768, JSON.stringify({format:'KASF-KCP-1',generation:2,dataFile:'active.kasf'})));
  kasf.children.set('unknown.tmp', new FakeFileHandle('unknown.tmp', 99));
  root.children.set('KASF_Rev099', kasf);
  const other = new FakeDirectoryHandle('other-app');
  other.children.set('private.bin', new FakeFileHandle('private.bin', 4096));
  root.children.set('other-app', other);
  const navigator = { storage: {
    async getDirectory() { return root; },
    async estimate() { return { usage: 9000, quota: 50000 }; },
    async persisted() { return false; }
  }};
  const context = { navigator, console, TextEncoder, TextDecoder, Blob, Uint8Array, DataView, JSON, Math, Date, Error, Map, Set };
  vm.runInNewContext(src, context, { timeout: 1000 });
  const api = context.__opfs;
  let info = await api.inspectStorage();
  assert.equal(info.directory, 'KASF_Rev099');
  assert.equal(info.scanMode, 'known-files-only');
  assert.equal(info.entries.length, 5);
  assert.equal(info.totalBytes, 3712);
  assert.equal(info.estimate.usage, 9000);
  assert.equal(info.persisted, false);
  assert.equal(kasf.entriesCalls, 0, 'must never enumerate OPFS entries');
  assert.deepEqual(Array.from(api.managedFiles), ['active.kasf', 'active.a.kasf', 'active.b.kasf', 'checkpoint.a.json', 'checkpoint.b.json']);

  await assert.rejects(() => api.deleteEntries(['active.kasf']), /参照されています/);
  const deleted = await api.deleteEntries(['active.a.kasf']);
  assert.deepEqual(Array.from(deleted), ['active.a.kasf']);
  info = await api.inspectStorage();
  assert.equal(info.entries.length, 4);
  assert(!info.entries.some(x => x.name === 'active.a.kasf'));
  assert(kasf.children.has('unknown.tmp'), 'unknown KASF directory contents must not be included in selected deletion');
  assert(root.children.has('other-app'), 'must not touch another app directory');

  await assert.rejects(() => api.deleteEntries(['unknown.tmp']), /KASF管理対象外/);
  await assert.rejects(() => api.deleteEntries(['../other-app']), /KASF管理対象外/);
  await assert.rejects(() => api.deleteEntries(['..\\other-app']), /KASF管理対象外/);
  const cleared = await api.deleteAllManaged();
  assert.equal(cleared, true);
  assert.equal(root.children.has('KASF_Rev099'), false);
  assert.equal(root.children.has('other-app'), true, 'must preserve unrelated OPFS data');
  info = await api.inspectStorage();
  assert.equal(info.exists, false);
  assert.equal(info.entries.length, 0);
  assert.equal(await api.deleteAllManaged(), false);
  console.log('PASS: named OPFS inspection, five-file allowlist, metadata dependency guard, path traversal rejection, KASF-only recursive clear, unrelated-origin preservation');
})().catch(err => { console.error(err); process.exit(1); });
