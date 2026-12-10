'use strict';
const fs = require('node:fs');
const assert = require('node:assert/strict');
const htmlPath = process.argv[2];
if (!htmlPath) throw new Error('Usage: node test-storage-backends.cjs <html-file>');
const html = fs.readFileSync(htmlPath, 'utf8');

// Public UI must retain the three persistent methods plus the in-memory fallback.
for (const [value, label] of [
  ['opfs', 'OPFS'],
  ['disk-folder', '物理ディスク・フォルダー'],
  ['disk', '直接逐次保存'],
  ['blob', 'Blob']
]) {
  assert.match(html, new RegExp(`<option value=["']${value}["'][^>]*>${label}`), `missing storage option ${value}`);
}
assert.match(html, /const KASF_DISK_STORE=\(\(\)=>\{/);
assert.match(html, /window\.showDirectoryPicker/);
assert.match(html, /window\.showSaveFilePicker/);
assert.match(html, /async function readMeta\(\{verifyPayload=false\}=\{\}\)/,
  'physical store must support verified previous-generation fallback');
assert.match(html, /metaCRC32C/);
assert.match(html, /async function removeChunksFrom\(dir,index\)/,
  'uncommitted physical chunk tails must be removed only after journal verification');
assert.match(html, /物理ディスクのチャンク\$\{index\}書き込み後検証に失敗/);
assert.match(html, /KCP書き出しを拒否: 物理ディスクのチェックポイントまたはデータCRC32Cが不正/);
assert.match(html, /物理ディスク保存データは存在しますが、チェックポイントがありません/,
  'orphaned physical data must not be silently overwritten');
assert.match(html, /参照チェックポイントを同時に選択/,
  'physical manager must guard referenced checkpoint payload files');
assert.match(html, /KASF_DISK_STORE\.open\(\)/);
assert.match(html, /store\.importKcp\(file\)/);
assert.match(html, /state\.checkpointStore\.exportKcp\(state\.checkpointMeta\)/);
assert.match(html, /if\(persistentStore\)\{\s*totalBytes=await opfs\.append\(kept\);/);
assert.match(html, /state\.outputBlob=persistentStore\?await opfs\.getFile\(\)/);
assert.match(html, /if\(diskWritable\)\{await diskWritable\.write\(kept\)/,
  'direct disk stream must remain a distinct route');
assert.match(html, /new Blob\(pieces,\{type:'application\/octet-stream'\}\)/,
  'Blob assembly fallback must remain available');
assert.match(html, /resumeMeta=await opfs\.readMeta\(\{verifyPayload:useDiskFolder\}\)/);
assert.match(html, /stableConfigStringify\(savedConfig\)===stableConfigStringify\(currentConfig\)/,
  'nested feature-policy settings must be part of exact resume compatibility');

// Execute the deep deterministic serializer against nested objects and arrays.
function extractFunction(source, signature) {
  const start = source.indexOf(signature);
  assert.notEqual(start, -1, `missing ${signature}`);
  const brace = source.indexOf('{', start);
  let depth = 0, quote = null, escaped = false, line = false, block = false;
  for (let i = brace; i < source.length; i++) {
    const c = source[i], n = source[i + 1];
    if (line) { if (c === '\n') line = false; continue; }
    if (block) { if (c === '*' && n === '/') { block = false; i++; } continue; }
    if (quote) { if (escaped) { escaped = false; continue; } if (c === '\\') { escaped = true; continue; } if (c === quote) quote = null; continue; }
    if (c === '/' && n === '/') { line = true; i++; continue; }
    if (c === '/' && n === '*') { block = true; i++; continue; }
    if (c === '"' || c === "'" || c === '`') { quote = c; continue; }
    if (c === '{') depth++;
    if (c === '}' && --depth === 0) return source.slice(start, i + 1);
  }
  throw new Error(`unterminated ${signature}`);
}
const stableFn = extractFunction(html, 'function stableConfigStringify(');
const stable = require('node:vm').runInNewContext(`(${stableFn})`);
const a = {quality: 'optimized', featurePolicy: {requested: {hpss: 'auto', kalman: 'off'}, resolved: {hpss: true}}};
const b = {featurePolicy: {resolved: {hpss: true}, requested: {kalman: 'off', hpss: 'auto'}}, quality: 'optimized'};
assert.equal(stable(a), stable(b), 'object key order must not alter compatibility');
assert.notEqual(stable(a), stable({...b, featurePolicy: {...b.featurePolicy, requested: {...b.featurePolicy.requested, hpss: 'off'}}}),
  'nested user feature changes must invalidate resume compatibility');

console.log('PASS: OPFS / physical-folder / direct-file / Blob routes, physical checkpoint validation, KCP, deletion guards, and nested config identity');
