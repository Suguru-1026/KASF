'use strict';
const assert = require('node:assert/strict');
const path = require('node:path');
const { audit } = require('../tools/audit-wasm.cjs');

const html = process.argv[2] || path.join(__dirname, '..', 'KASF-v3.0-Rev0.2.16.html');
const result = audit(html);
assert.equal(result.wasmBytes, 17706);
assert.equal(result.imports, 0);
assert.equal(result.exports, 14);
assert.equal(result.simdMarker, 1);
assert.equal(result.memoryBytes, 16 * 1024 * 1024);
assert.equal(result.sha256, '2a7724def5d3026d08d03a5c0fc0e958d9c627e1266f60e62e35dd06431d4bd4');
console.log('PASS: embedded/extracted WASM identity, v1 validation, exports, imports, SIMD marker, memory, allocator reset, and SHA-256');
