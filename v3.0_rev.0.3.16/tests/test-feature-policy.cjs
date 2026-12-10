'use strict';
const fs = require('node:fs');
const vm = require('node:vm');
const assert = require('node:assert/strict');

const htmlPath = process.argv[2];
if (!htmlPath) throw new Error('Usage: node test-feature-policy.cjs <html-file>');
const html = fs.readFileSync(htmlPath, 'utf8');

function extractFunction(source, signature) {
  const start = source.indexOf(signature);
  assert.notEqual(start, -1, `missing ${signature}`);
  const brace = source.indexOf('{', start);
  let depth = 0;
  let quote = null;
  let escaped = false;
  let lineComment = false;
  let blockComment = false;
  for (let i = brace; i < source.length; i++) {
    const c = source[i], n = source[i + 1];
    if (lineComment) { if (c === '\n') lineComment = false; continue; }
    if (blockComment) { if (c === '*' && n === '/') { blockComment = false; i++; } continue; }
    if (quote) {
      if (escaped) { escaped = false; continue; }
      if (c === '\\') { escaped = true; continue; }
      if (c === quote) quote = null;
      continue;
    }
    if (c === '/' && n === '/') { lineComment = true; i++; continue; }
    if (c === '/' && n === '*') { blockComment = true; i++; continue; }
    if (c === '"' || c === "'" || c === '`') { quote = c; continue; }
    if (c === '{') depth++;
    if (c === '}' && --depth === 0) return source.slice(start, i + 1);
  }
  throw new Error(`unterminated ${signature}`);
}

const functionSource = extractFunction(html, 'function resolveKASFFeaturePolicy(');
const resolve = vm.runInNewContext(`(${functionSource})`);
const auto = {qrp:'auto',hpss:'auto',kalman:'auto',jars:'auto',sbd:'auto',mra:'auto',kase:'auto',ppr:'auto',gpo:'auto',dualWindow:'auto'};

const legacy = resolve('legacy', auto);
assert.equal(legacy.detailEnabled, false);
assert.equal(legacy.recoveryMode, 'off');
assert.equal(legacy.balanceMode, 'off');
assert.equal(legacy.mraMode, 'off');
assert.equal(legacy.kaseEnabled, false);
assert.equal(legacy.pprEnabled, false);
assert.equal(legacy.jointRefineEnabled, false);
assert.equal(legacy.dualWindowEnabled, false);

const optimized = resolve('optimized', auto);
assert.equal(optimized.detailEnabled, true);
assert.equal(optimized.recoveryMode, 'hpss');
assert.equal(optimized.balanceMode, 'diagnostic');
assert.equal(optimized.mraMode, 'balanced');
assert.equal(optimized.kaseEnabled, false);
assert.equal(optimized.pprEnabled, true);
assert.equal(optimized.jointRefineEnabled, true);
assert.equal(optimized.dualWindowEnabled, true);

const precision = resolve('precision', auto);
assert.equal(precision.recoveryMode, 'both');
assert.equal(precision.balanceMode, 'safe');
assert.equal(precision.mraMode, 'deep');
assert.equal(precision.kaseEnabled, true);

const extreme = resolve('extreme', auto);
assert.equal(extreme.recoveryMode, 'jars');
assert.equal(extreme.balanceMode, 'full');
assert.equal(extreme.mraMode, 'research');
assert.equal(extreme.resolved.jars, true);

const manual = resolve('optimized', { ...auto, qrp:'on', hpss:'off', kalman:'on', jars:'on', sbd:'full', mra:'maximum', kase:'on', ppr:'on', gpo:'off', dualWindow:'on' });
assert.equal(manual.detailEnabled, true, 'manual QRP ON overrides Legacy AUTO');
assert.equal(manual.recoveryMode, 'kalman', 'explicit HPSS OFF prevents JARS dependency activation');
assert.equal(manual.balanceMode, 'full');
assert.equal(manual.mraMode, 'research');
assert.equal(manual.kaseEnabled, true);
assert.equal(manual.kaseForce, true);
assert.deepEqual(Array.from(manual.warnings), []);
assert.equal(manual.pprEnabled, true);
assert.equal(manual.jointRefineEnabled, false);
assert.equal(manual.dualWindowEnabled, true);

const legacyForced = resolve('legacy', { ...auto, kase:'on', dualWindow:'on' });
assert.equal(legacyForced.kaseEnabled, false);
assert.equal(legacyForced.dualWindowEnabled, false);
assert.equal(legacyForced.warnings.length, 2, 'unavailable forced features must be reported');

const pprBlocked = resolve('optimized', { ...auto, ppr:'on', coherentFFT:false });
assert.equal(pprBlocked.pprEnabled, false);
assert.equal(pprBlocked.warnings.length, 1, 'PPR dependency block must be explained');

const integrated = resolve('optimized', { ...auto, jars:'on' });
assert.equal(integrated.recoveryMode, 'jars', 'manual JARS ON activates both dependencies unless explicitly OFF');
assert.equal(integrated.hpssEnabled, true);
assert.equal(integrated.kalmanEnabled, true);

for (const id of ['detailMode','hpssMode','kalmanMode','jarsMode','balanceMode','mraMode','kaseMode','pprMode','gpoMode','dualWindowMode']) {
  assert.match(html, new RegExp(`id=["']${id}["']`), `missing UI selector ${id}`);
}
const allIds = [...html.matchAll(/\bid=["']([^"']+)["']/g)].map(m => m[1]);
const duplicateIds = allIds.filter((id, index) => allIds.indexOf(id) !== index);
assert.deepEqual(duplicateIds, [], 'HTML IDs must be unique');
const referencedIds = [...html.matchAll(/\$\(["']([^"']+)["']\)/g)].map(m => m[1]);
for (const id of referencedIds) assert.ok(allIds.includes(id), `missing referenced DOM id ${id}`);

for (const removed of ['experimentMode','detailEnabled','kaseEnabled','dualWindowEnabled','jointRefineEnabled']) {
  assert.doesNotMatch(html, new RegExp(`id=["']${removed}["']`), `legacy UI control ${removed} remains`);
}
assert.match(html, /mode==='both'\|\|mode==='jars'/, 'independent simultaneous HPSS + Kalman path missing');
assert.match(html, /config\.kaseForce===true/, 'manual KASE force path missing');
assert.match(html, /pprEnabled!==false/, 'independent PPR gate missing');

console.log('PASS: AUTO/ON/OFF resolution, quality profiles, manual overrides, JARS dependency rules, and UI wiring');
