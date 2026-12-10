'use strict';
const fs = require('node:fs');
const assert = require('node:assert/strict');
const htmlPath = process.argv[2];
if (!htmlPath) throw new Error('Usage: node test-runtime-config.cjs <html-file>');
const html = fs.readFileSync(htmlPath, 'utf8');

assert.match(html, /function embeddedWorker\(id,wasmMode='wasm'\)/,
  'worker factory must accept a snapshotted WASM mode');
const workerStart = html.indexOf('function embeddedWorker(');
const workerEnd = html.indexOf('\nfunction ', workerStart + 10);
const workerFactory = html.slice(workerStart, workerEnd > workerStart ? workerEnd : workerStart + 2500);
assert.match(workerFactory, /const useWasm=wasmMode!=='js'/,
  'worker factory must use the supplied immutable mode');
assert.doesNotMatch(workerFactory, /\$\(['"]wasmMode['"]\)/,
  'worker factory must not read mutable DOM state');

const calls = [...html.matchAll(/embeddedWorker\(['"]embedded-worker-[ab]['"]([^)]*)\)/g)];
assert.ok(calls.length >= 5, 'expected all encoder/analyzer worker creation sites');
for (const call of calls) assert.match(call[1], /^\s*,\s*config\.wasmMode\s*$/,
  `worker creation must use frozen config.wasmMode: ${call[0]}`);

assert.match(html, /const config=\{quality,wasmMode:\$\('wasmMode'\)\.value,/,
  'WASM mode must be captured in the job config');
const startHandler = html.slice(html.indexOf('async function start(){'), html.indexOf('async function startChunked('));
const configDeclarationAt = startHandler.indexOf('const config={');
const startLogAt = startHandler.indexOf('生成開始:');
assert.ok(configDeclarationAt > 0 && startLogAt > 0, 'start handler must contain config and start log');
assert.ok(startLogAt < configDeclarationAt, 'start log currently precedes config construction');
assert.match(startHandler.slice(0, configDeclarationAt), /WASM=\$\{\$\('wasmMode'\)\.value\}/,
  'start log must read the selector directly before the config snapshot exists');
assert.doesNotMatch(startHandler.slice(0, configDeclarationAt), /WASM=\$\{config\.wasmMode\}/,
  'start log must not read config before its declaration');

assert.match(html, /const configKey=JSON\.stringify\(makeLegacyKcpConfig\(config\)\)/,
  'legacy-projected job config must participate in checkpoint compatibility');
const busy = html.slice(html.indexOf('function setBusy('), html.indexOf('\nfunction dispose(', html.indexOf('function setBusy(')));
assert.match(busy, /'quality','wasmMode'/,
  'WASM selector must be locked during active jobs');
assert.match(html, /KASF-v3-R0-2-16\.kcp/,
  'KCP export filename must use the current generator revision');
assert.match(html, /KASF-v3-R0-2-16-.*\.kasf/,
  'KASF output filename must use the current generator revision');

console.log('PASS: immutable WASM mode snapshot, worker recreation consistency, checkpoint config identity, UI lock, and revisioned output names');
