'use strict';
const fs = require('node:fs');
const vm = require('node:vm');
const assert = require('node:assert/strict');

const htmlPath = process.argv[2];
const v2Path = process.argv[3] || null;
if (!htmlPath) throw new Error('Usage: node test-kcp-v2-compat.cjs <v3-html> [v2-0.9.21-html]');
const html = fs.readFileSync(htmlPath, 'utf8');
const v2Html = v2Path ? fs.readFileSync(v2Path, 'utf8') : null;

function extractFunction(source, signature) {
  const start = source.indexOf(signature);
  assert.notEqual(start, -1, `missing ${signature}`);
  const brace = source.indexOf('{', start);
  let depth = 0, quote = null, escaped = false, lineComment = false, blockComment = false;
  for (let i = brace; i < source.length; i++) {
    const c = source[i], n = source[i + 1];
    if (lineComment) { if (c === '\n') lineComment = false; continue; }
    if (blockComment) { if (c === '*' && n === '/') { blockComment = false; i++; } continue; }
    if (quote) { if (escaped) { escaped = false; continue; } if (c === '\\') { escaped = true; continue; } if (c === quote) quote = null; continue; }
    if (c === '/' && n === '/') { lineComment = true; i++; continue; }
    if (c === '/' && n === '*') { blockComment = true; i++; continue; }
    if (c === '"' || c === "'" || c === '`') { quote = c; continue; }
    if (c === '{') depth++;
    if (c === '}' && --depth === 0) return source.slice(start, i + 1);
  }
  throw new Error(`unterminated ${signature}`);
}

const panel = html.match(/<div\b(?=[^>]*id="featurePolicyPanel")([^>]*)>/);
assert.ok(panel && /\bhidden\b/.test(panel[1]), 'internal policy controls must not be visible');
assert.match(html, /<div id="featurePolicyPanel" hidden aria-hidden="true">/, '02-B must be removed as a visible panel/container');
assert.match(html, /Internal feature-policy state only/, 'hidden policy implementation comment missing');
for (const id of ['detailMode','hpssMode','kalmanMode','jarsMode','balanceMode','mraMode','kaseMode','pprMode','gpoMode','dualWindowMode']) {
  assert.match(html, new RegExp(`id=["']${id}["']`), `internal policy input ${id} missing`);
}

const helperSource = extractFunction(html, 'function makeLegacyKcpConfig(');
const makeLegacy = vm.runInNewContext(`(${helperSource})`);
const cfg = {
  quality:'precision', wasmMode:'wasm', tceMode:'C', frameMs:10, analysisWindowMode:'linked', rate:'44100',
  workerBWindow:'multi', workerBAmpWindow:'blackmanharris', workerBPhaseWindow:'hann',
  dualWindowEnabled:true, jointRefineEnabled:true, jointRefineWindows:256, jointRefinePerFrame:1,
  workerBDensity:'dense', maxComponents:512, threshold:0.005, frequencyDetectGain:2, frequencyNoiseGuard:2,
  dcPolicy:'guarded', phaseMode:'ppr', phaseJumpGuard:'conservative', musicalNoiseGuard:'conservative',
  phaseRefitWindows:256, phaseRefitPerFrame:3, kaseEnabled:true, kaseForce:false, detailEnabled:true,
  pprEnabled:true, coherentFFT:true, upperRecovery:false, experimentMode:'both', balanceMode:'safe',
  balanceWindows:12, mraMode:'deep', mraWindows:96, featurePolicy:{requested:{}}, cacheFFT:true,
  workBudgetFraction:1, workBudgetMode:'adaptive', legacyAttack:false, diagnostics:false, diagnosticsSeconds:2
};
const projected = makeLegacy(cfg);
const expectedOrder = [
  'quality','tceMode','frameMs','analysisWindowMode','rate','workerBWindow','workerBAmpWindow','workerBPhaseWindow',
  'dualWindowEnabled','jointRefineEnabled','jointRefineWindows','jointRefinePerFrame','workerBDensity','maxComponents',
  'threshold','frequencyDetectGain','frequencyNoiseGuard','dcPolicy','phaseMode','phaseJumpGuard','musicalNoiseGuard',
  'phaseRefitWindows','phaseRefitPerFrame','kaseEnabled','detailEnabled','coherentFFT','upperRecovery','experimentMode',
  'balanceMode','balanceWindows','mraMode','mraWindows','cacheFFT','workBudgetFraction','workBudgetMode','legacyAttack',
  'diagnostics','diagnosticsSeconds'
];
assert.deepEqual(Object.keys(projected), expectedOrder, 'KCP configKey must preserve v2 Rev.0.9.21 field order');
assert.equal(projected.experimentMode, '__v3_independent_hpss_kalman__', 'unrepresentable independent HPSS+Kalman must remain readable but never silently resume in v2 as JARS');
assert.equal(projected.phaseMode, 'ppr');
const representable = makeLegacy({...cfg, experimentMode:'jars'});
assert.equal(representable.experimentMode, 'jars', 'v2-supported JARS mode remains compatible');
assert.ok(!('wasmMode' in projected) && !('featurePolicy' in projected) && !('kaseForce' in projected), 'v3-only policy fields must not leak into legacy configKey');

// Confirm the exact v2 config-builder schema, key order, and generated values when the reference HTML is supplied.
if (v2Html) {
  const v2ConfigAt = v2Html.indexOf('const config={quality');
  assert.notEqual(v2ConfigAt, -1, 'v2 config builder missing');
  const v2ConfigEnd = v2Html.indexOf('};', v2ConfigAt) + 1;
  const v2Expr = v2Html.slice(v2ConfigAt + 'const config='.length, v2ConfigEnd);
  const v2Keys = ['quality', ...[...v2Expr.matchAll(/(?:^|,)\s*([A-Za-z_$][\w$]*)\s*:/g)].map(m => m[1])];
  assert.deepEqual(Object.keys(projected), v2Keys, 'legacy projection must match the actual v2 config schema and insertion order');
  const v2Built = vm.runInNewContext(`(${v2Expr})`, {
    quality: representable.quality,
    $: id => ({ value: representable[id], checked: representable[id] })
  });
  assert.deepEqual(JSON.parse(JSON.stringify(representable)), JSON.parse(JSON.stringify(v2Built)), 'representable projected config values must be reproducible by the actual v2 config builder');
  assert.notEqual(JSON.stringify(projected), JSON.stringify(v2Built), 'v2 JARS must not match v3 independent HPSS + Kalman config');
  assert.doesNotMatch(v2Html, /option\s+value="__v3_independent_hpss_kalman__"/, 'v2 UI must not expose the v3-only compatibility sentinel');
  assert.match(v2Html, /resumeMeta\.configKey===configKey/, 'v2 Rev.0.9.21 resume path must compare the legacy configKey');
  assert.match(v2Html, /KCP1/, 'v2 Rev.0.9.21 must retain the KCP1 import path');
}

// Exercise the same metadata-CRC/structural contract used by v2 KCP1.
function crc32cUpdate(crc, bytes) {
  for (let i = 0; i < bytes.length; i++) { crc ^= bytes[i]; for (let bit = 0; bit < 8; bit++) crc = (crc >>> 1) ^ ((crc & 1) ? 0x82f63b78 : 0); }
  return crc >>> 0;
}
function crc32c(bytes) { return (crc32cUpdate(0xffffffff, bytes) ^ 0xffffffff) >>> 0; }
const checkMeta = (m) => {
  if (!m || m.format !== 'KASF-KCP-1' || !Number.isSafeInteger(m.generation) || m.generation < 0) return 'format';
  if (m.metaCRC32C != null) { const copy = {...m}; delete copy.metaCRC32C; if (!Number.isSafeInteger(m.metaCRC32C) || m.metaCRC32C !== crc32c(new TextEncoder().encode(JSON.stringify(copy)))) return 'metaCRC32C'; }
  if (!Number.isSafeInteger(m.committedBytes) || m.committedBytes < 32) return 'committedBytes';
  if (!Number.isSafeInteger(m.nextChunk) || m.nextChunk < 0) return 'nextChunk';
  if (!Array.isArray(m.records) || m.records.length !== m.nextChunk) return 'records';
  if (!['active.kasf','active.a.kasf','active.b.kasf'].includes(m.dataFile || 'active.kasf')) return 'dataFile';
  let offset = 32;
  for (const r of m.records) { if (!r || !Number.isSafeInteger(r.offset) || !Number.isSafeInteger(r.length) || r.offset !== offset || r.length <= 0 || !Number.isSafeInteger(r.crc32c)) return 'record'; offset += r.length; }
  if (offset !== m.committedBytes) return 'committedBytes/records';
  return null;
};
const meta = {
  format:'KASF-KCP-1', generation:1, committedBytes:32, nextChunk:0, records:[],
  dataFile:'active.a.kasf', configKey:JSON.stringify(projected),
  engineConfigKey:JSON.stringify(cfg)
};
meta.metaCRC32C = crc32c(new TextEncoder().encode(JSON.stringify(meta)));
assert.equal(checkMeta(meta), null, 'KCP1 metadata with the additive v3 engineConfigKey must pass the legacy metadata structure/CRC contract');
if (v2Html) {
  const structuralSource = extractFunction(v2Html, 'function structuralCheck(meta)');
  const structuralCheck = vm.runInNewContext(`(${structuralSource})`, {
    crc32c,
    enc: { encode: value => new TextEncoder().encode(value) },
    fileNameFor: m => { const name=m.dataFile||'active.kasf'; if(!['active.kasf','active.a.kasf','active.b.kasf'].includes(name)) throw Error('bad dataFile'); return name; }
  });
  assert.equal(structuralCheck(meta), null, 'actual v2 Rev.0.9.21 structuralCheck must accept additive engineConfigKey');
}

// Verify that a v2 KCP without engineConfigKey migrates legacy feature flags into hidden AUTO policy inputs.
const applySource = extractFunction(html, 'function applyImportedKcpConfig(meta)');
const nodeMap = new Map();
const checkboxIds = new Set(['coherentFFT','upperRecovery','cacheFFT','diagnostics']);
function parseControl(id) {
  const escaped=id.replace(/[.*+?^${}()|[\]\\]/g,'\\$&');
  const selectRe=new RegExp(`<select\\b(?=[^>]*\\bid=["']${escaped}["'])[^>]*>([\\s\\S]*?)<\\/select>`,'i');
  const sm=html.match(selectRe);
  if(sm){
    const options=[...sm[1].matchAll(/<option\b[^>]*value=["']([^"']*)["'][^>]*>/gi)].map(m=>({value:m[1]}));
    return {tagName:'SELECT',type:'select',options};
  }
  const inputRe=new RegExp(`<input\\b(?=[^>]*\\bid=["']${escaped}["'])[^>]*>`,'i');
  const im=html.match(inputRe);
  const type=im?.[0].match(/\btype=["']([^"']+)["']/i)?.[1]||'text';
  return {tagName:'INPUT',type,options:[]};
}
function getNode(id) {
  if (!nodeMap.has(id)) {
    const info=parseControl(id);
    const node={...info,value:'',checked:false,dispatchEvent(){}};
    Object.defineProperty(node,'value',{get(){return this._value??'';},set(v){this._value=String(v);}});
    nodeMap.set(id,node);
  }
  return nodeMap.get(id);
}
const syncSource=extractFunction(html,'function syncLegacyUiFromEngine()');
const applyImported = vm.runInNewContext(`(()=>{${syncSource}\n${applySource}\nreturn applyImportedKcpConfig;})()`, {
  parseJsonConfig: value => { try { return typeof value==='string'?JSON.parse(value):value; } catch { return null; } },
  $: getNode,
  document:{getElementById:getNode},
  Event: class Event { constructor(type,opts){this.type=type;this.opts=opts;} },
  updateUI(){}, console
});
const oldV2={
  quality:'extreme',tceMode:'C',frameMs:5,analysisWindowMode:'linked',rate:'native',
  workerBWindow:'multi',workerBAmpWindow:'blackmanharris',workerBPhaseWindow:'hann',
  dualWindowEnabled:true,jointRefineEnabled:true,jointRefineWindows:0,jointRefinePerFrame:3,
  workerBDensity:'maximum',maxComponents:1024,threshold:0.005,frequencyDetectGain:4,frequencyNoiseGuard:2,
  dcPolicy:'guarded',phaseMode:'ppr',phaseJumpGuard:'conservative',musicalNoiseGuard:'conservative',
  phaseRefitWindows:4096,phaseRefitPerFrame:6,kaseEnabled:true,detailEnabled:true,coherentFFT:true,
  upperRecovery:false,experimentMode:'jars',balanceMode:'full',balanceWindows:24,mraMode:'research',
  mraWindows:96,cacheFFT:true,workBudgetFraction:1,workBudgetMode:'off',legacyAttack:false,
  diagnostics:false,diagnosticsSeconds:2
};
const restored=applyImported({format:'KASF-KCP-1',generation:270,nextChunk:269,configKey:JSON.stringify(oldV2)});
assert.equal(restored.source,'legacy-kcp1-config');
assert.equal(getNode('quality').value,'extreme');
assert.equal(getNode('frameMs').value,'5');
assert.equal(getNode('rate').value,'native');
assert.equal(getNode('maxComponents').value,'1024');
assert.equal(getNode('phaseMode').value,'ppr');
assert.equal(getNode('phaseRefitWindows').value,'4096');
assert.equal(getNode('hpssMode').value,'on');
assert.equal(getNode('kalmanMode').value,'on');
assert.equal(getNode('jarsMode').value,'on');
assert.equal(getNode('balanceMode').value,'full');
assert.equal(getNode('balanceWindows').value,'24');
assert.equal(getNode('mraMode').value,'maximum');
assert.equal(getNode('mraWindows').value,'96');
assert.equal(getNode('kaseMode').value,'auto');
assert.equal(getNode('pprMode').value,'on');
assert.equal(getNode('gpoMode').value,'on');
assert.equal(getNode('dualWindowMode').value,'on');
assert.equal(getNode('legacyExperimentMode').value,'jars');
assert.equal(getNode('legacyBalanceMode').value,'full');
assert.equal(getNode('legacyMraMode').value,'research');
assert.equal(getNode('legacyKaseEnabled').checked,true);
assert.equal(getNode('legacyJointRefineEnabled').checked,true);
assert.equal(getNode('legacyDualWindowEnabled').checked,true);
assert.equal(getNode('memoryMiB').value,'', 'v2 settings must not invent a RAM budget absent from old configKey');
assert.deepEqual(Array.from(restored.skipped),[], 'all settings represented by this legacy config should map to real v3 controls');
assert.equal(restored.applied,39,'legacy v2 settings must restore the complete v3 UI/internal projection');

// Round-trip the exact legacy settings fixture through the current v3 feature-policy resolver
// and config builder. A UI restore that cannot reproduce the original configKey must not be
// considered resume-compatible.
const resolveSource=extractFunction(html,'function resolveKASFFeaturePolicy(');
const resolvePolicy=vm.runInNewContext(`(${resolveSource})`);
const policy=resolvePolicy('extreme',{qrp:'on',hpss:'on',kalman:'on',jars:'on',sbd:'full',mra:'maximum',kase:'auto',ppr:'on',gpo:'on',dualWindow:'on',coherentFFT:true});
const roundTripConfig={
 quality:oldV2.quality,wasmMode:'wasm',tceMode:oldV2.tceMode,frameMs:oldV2.frameMs,
 analysisWindowMode:oldV2.analysisWindowMode,rate:oldV2.rate,
 workerBWindow:oldV2.workerBWindow,workerBAmpWindow:oldV2.workerBAmpWindow,workerBPhaseWindow:oldV2.workerBPhaseWindow,
 dualWindowEnabled:policy.dualWindowEnabled,jointRefineEnabled:policy.jointRefineEnabled,
 jointRefineWindows:oldV2.jointRefineWindows,jointRefinePerFrame:oldV2.jointRefinePerFrame,
 workerBDensity:oldV2.workerBDensity,maxComponents:oldV2.maxComponents,threshold:oldV2.threshold,
 frequencyDetectGain:oldV2.frequencyDetectGain,frequencyNoiseGuard:oldV2.frequencyNoiseGuard,dcPolicy:oldV2.dcPolicy,
 phaseMode:oldV2.phaseMode,phaseJumpGuard:oldV2.phaseJumpGuard,musicalNoiseGuard:oldV2.musicalNoiseGuard,
 phaseRefitWindows:oldV2.phaseRefitWindows,phaseRefitPerFrame:oldV2.phaseRefitPerFrame,
 kaseEnabled:policy.kaseEnabled,kaseForce:policy.kaseForce,detailEnabled:policy.detailEnabled,
 pprEnabled:policy.pprEnabled,coherentFFT:oldV2.coherentFFT,upperRecovery:oldV2.upperRecovery,
 experimentMode:policy.recoveryMode,balanceMode:policy.balanceMode,balanceWindows:oldV2.balanceWindows,
 mraMode:policy.mraMode,mraWindows:oldV2.mraWindows,featurePolicy:policy,cacheFFT:oldV2.cacheFFT,
 workBudgetFraction:1,workBudgetMode:oldV2.workBudgetMode,legacyAttack:false,
 diagnostics:oldV2.diagnostics,diagnosticsSeconds:oldV2.diagnosticsSeconds
};
assert.deepEqual(JSON.parse(JSON.stringify(makeLegacy(roundTripConfig))),oldV2,
  'restored v2 settings must rebuild the exact original v2 configKey so resume can pass config comparison');

// Current-version resume checks must bind the extension while allowing old KCP1 files without it.
assert.match(html, /const savedEngineConfig=parseJsonValue\(resumeMeta\.engineConfigKey\)/);
assert.match(html, /const engineConfigMatches=!savedEngineConfig\|\|/);
assert.match(html, /const engineConfigKey=JSON\.stringify\(config\)/);
assert.match(html, /writeMeta\(\{sourceFingerprint,planKey,configKey,engineConfigKey,/);
assert.match(html, /'jointRefineWindows','jointRefinePerFrame'/, 'KCP restoration must restore hidden GPO tuning controls');
const folderRestoreAt = html.indexOf("$('diskFolderPick').addEventListener('click'");
assert.notEqual(folderRestoreAt, -1, 'physical folder picker restore handler missing');
const folderRestoreEnd = html.indexOf("$('opfsRefresh').addEventListener", folderRestoreAt);
const folderRestoreSource = html.slice(folderRestoreAt, folderRestoreEnd);
assert.match(folderRestoreSource, /saved=await disk\.readMeta\(\)/, 'settings must restore from A/B metadata on folder selection like v2');
assert.doesNotMatch(folderRestoreSource, /readMeta\(\{verifyPayload:true\}\)/, 'folder selection should not make settings restoration depend on payload verification');
assert.match(html, /resumeMeta=await opfs\.readMeta\(\{verifyPayload:useDiskFolder\}\)/, 'full physical payload verification must still occur during resume');

console.log(`PASS: Rev.0.2.2 UI adapter, 39-item legacy settings restore, v2 configKey roundtrip, KCP1 metadata CRC, and additive engine config key${v2Html ? ' (checked against v2 Rev.0.9.21 source)' : ''}`);
