#!/usr/bin/env node
'use strict';

const fs = require('node:fs');
const path = require('node:path');
const crypto = require('node:crypto');
const assert = require('node:assert/strict');

const ROOT = path.resolve(__dirname, '..');
const DEFAULT_HTML = path.join(ROOT, 'KASF-v3.0-Rev0.2.16.html');
const WASM_PATH = path.join(ROOT, 'wasm', 'kasf-kernel-original.wasm');
const MANIFEST_PATH = path.join(ROOT, 'wasm', 'manifest.json');

function sha256(buffer) {
  return crypto.createHash('sha256').update(buffer).digest('hex');
}

function extractEmbeddedWasm(htmlText) {
  const match = htmlText.match(
    /<script\s+id=["']kasf-wasm-binary["']\s+type=["']text\/plain["']\s*>([\s\S]*?)<\/script>/i,
  );
  assert.ok(match, 'kasf-wasm-binary script block was not found');
  const base64 = match[1].replace(/\s+/g, '');
  assert.ok(base64.length > 0, 'embedded WASM Base64 block is empty');
  return Buffer.from(base64, 'base64');
}

function sortByName(items) {
  return [...items].sort((a, b) => a.name.localeCompare(b.name));
}

function audit(htmlPath = DEFAULT_HTML) {
  const html = fs.readFileSync(htmlPath, 'utf8');
  const embedded = extractEmbeddedWasm(html);
  const archived = fs.readFileSync(WASM_PATH);
  const manifest = JSON.parse(fs.readFileSync(MANIFEST_PATH, 'utf8'));
  const expected = manifest.module;

  assert.equal(embedded.length, expected.size_bytes, 'embedded WASM size mismatch');
  assert.equal(sha256(embedded), expected.sha256, 'embedded WASM SHA-256 mismatch');
  assert.ok(embedded.equals(archived), 'archived WASM does not match HTML embedded binary');
  assert.equal(sha256(archived), expected.sha256, 'archived WASM SHA-256 mismatch');
  assert.deepEqual([...archived.subarray(0, 8)], [0x00, 0x61, 0x73, 0x6d, 0x01, 0x00, 0x00, 0x00], 'invalid WASM v1 header');

  const module = new WebAssembly.Module(archived);
  const actualImports = sortByName(WebAssembly.Module.imports(module));
  const actualExports = sortByName(WebAssembly.Module.exports(module));
  const expectedExports = sortByName(manifest.exports.map(({name, kind}) => ({name, kind})));

  assert.deepEqual(actualImports, expected.moduleImports || [], 'WASM imports differ from manifest');
  assert.deepEqual(actualExports, expectedExports, 'WASM export list differs from manifest');

  const instance = new WebAssembly.Instance(module, {});
  assert.equal(instance.exports.kasf_simd_enabled(), 1, 'SIMD capability marker mismatch');
  assert.ok(instance.exports.memory instanceof WebAssembly.Memory, 'exported linear memory missing');
  assert.equal(instance.exports.memory.buffer.byteLength, expected.initial_memory_bytes_observed_in_node,
    'initial WASM memory size mismatch');

  instance.exports.kasf_reset_heap();
  const firstPtr = instance.exports.kasf_alloc(1);
  assert.equal(firstPtr, expected.allocator_first_pointer_after_reset, 'allocator reset/first allocation mismatch');
  instance.exports.kasf_reset_heap();
  assert.equal(instance.exports.kasf_alloc(1), firstPtr, 'allocator reset is not deterministic');

  return {
    html: path.relative(ROOT, htmlPath),
    wasmBytes: archived.length,
    sha256: sha256(archived),
    imports: actualImports.length,
    exports: actualExports.length,
    simdMarker: instance.exports.kasf_simd_enabled(),
    memoryBytes: instance.exports.memory.buffer.byteLength,
    firstAllocation: firstPtr,
  };
}

if (require.main === module) {
  try {
    const htmlArg = process.argv[2] ? path.resolve(process.argv[2]) : DEFAULT_HTML;
    const result = audit(htmlArg);
    process.stdout.write(
      `PASS: embedded WASM matches archived binary; ${result.exports} exports; ` +
      `${result.imports} imports; SIMD=${result.simdMarker}; ` +
      `memory=${result.memoryBytes} bytes; SHA-256=${result.sha256}\n`,
    );
  } catch (error) {
    process.stderr.write(`FAIL: ${error && error.stack ? error.stack : String(error)}\n`);
    process.exitCode = 1;
  }
}

module.exports = { audit, extractEmbeddedWasm, sha256 };
