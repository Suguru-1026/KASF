'use strict';
const fs=require('node:fs');
const vm=require('node:vm');
const assert=require('node:assert/strict');
const htmlPath=process.argv[2];
if(!htmlPath)throw new Error('Usage: node test-ui-v022-compat.cjs <html-file>');
const html=fs.readFileSync(htmlPath,'utf8');
function extract(source,signature){
 const start=source.indexOf(signature);assert.notEqual(start,-1,`missing ${signature}`);
 const brace=source.indexOf('{',start);let depth=0,quote=null,escaped=false,line=false,block=false;
 for(let i=brace;i<source.length;i++){const c=source[i],n=source[i+1];
  if(line){if(c==='\n')line=false;continue;}if(block){if(c==='*'&&n==='/'){block=false;i++;}continue;}
  if(quote){if(escaped){escaped=false;continue;}if(c==='\\'){escaped=true;continue;}if(c===quote)quote=null;continue;}
  if(c==='/'&&n==='/'){line=true;i++;continue;}if(c==='/'&&n==='*'){block=true;i++;continue;}
  if(c==='"'||c==="'"||c==='`'){quote=c;continue;}if(c==='{')depth++;if(c==='}'&&--depth===0)return source.slice(start,i+1);
 }
 throw new Error(`unterminated ${signature}`);
}
const ids=['legacyDetailEnabled','legacyExperimentMode','legacyBalanceMode','legacyBalanceWindows','legacyMraMode','legacyMraWindows','legacyKaseEnabled','legacyDualWindowEnabled','legacyJointRefineEnabled','legacyJointRefineWindows','legacyJointRefinePerFrame','quality','pprMode','detailMode','hpssMode','kalmanMode','jarsMode','balanceMode','mraMode','kaseMode','dualWindowMode','gpoMode','balanceWindows','mraWindows','jointRefineWindows','jointRefinePerFrame'];
const elements={};
for(const id of ids)elements[id]={id,value:'auto',checked:false,options:[]};
for(const v of ['off','hpss','kalman','jars','both'])elements.legacyExperimentMode.options.push({value:v});
elements.quality.value='optimized';
elements.legacyDetailEnabled.checked=true;
elements.legacyExperimentMode.value='off';
elements.legacyBalanceMode.value='diagnostic';
elements.legacyBalanceWindows.value='12';
elements.legacyMraMode.value='balanced';
elements.legacyMraWindows.value='96';
elements.legacyKaseEnabled.checked=true;
elements.legacyDualWindowEnabled.checked=true;
elements.legacyJointRefineEnabled.checked=true;
elements.legacyJointRefineWindows.value='256';
elements.legacyJointRefinePerFrame.value='1';
const context={document:{getElementById:id=>elements[id]||null}};vm.createContext(context);
const toEngine=extract(html,'function syncLegacyUiToEngine(');
const fromEngine=extract(html,'function syncLegacyUiFromEngine(');
vm.runInContext(toEngine+'\n'+fromEngine,context);
context.syncLegacyUiToEngine();
assert.equal(elements.detailMode.value,'on');
assert.equal(elements.hpssMode.value,'off');assert.equal(elements.kalmanMode.value,'off');assert.equal(elements.jarsMode.value,'off');
assert.equal(elements.balanceMode.value,'diagnostic');assert.equal(elements.mraMode.value,'balanced');
assert.equal(elements.kaseMode.value,'auto','legacy KASE checkbox must allow Precision/Extreme, not force Optimized');
assert.equal(elements.dualWindowMode.value,'on');assert.equal(elements.gpoMode.value,'on');
assert.equal(elements.jointRefineWindows.value,'256');assert.equal(elements.jointRefinePerFrame.value,'1');
// Hybrid UI modes map to distinct engine paths.
elements.legacyExperimentMode.value='hpss';context.syncLegacyUiToEngine();assert.equal(elements.hpssMode.value,'on');assert.equal(elements.kalmanMode.value,'off');
elements.legacyExperimentMode.value='kalman';context.syncLegacyUiToEngine();assert.equal(elements.hpssMode.value,'off');assert.equal(elements.kalmanMode.value,'on');
elements.legacyExperimentMode.value='jars';context.syncLegacyUiToEngine();assert.equal(elements.jarsMode.value,'on');
// AUTO v3 checkpoint values are reflected in the older UI without relabeling independent HPSS+Kalman as JARS.
elements.quality.value='optimized';
for(const id of ['detailMode','hpssMode','kalmanMode','jarsMode','balanceMode','mraMode','kaseMode','dualWindowMode','gpoMode'])elements[id].value='auto';
elements.balanceWindows.value='24';elements.mraWindows.value='192';
context.syncLegacyUiFromEngine();
assert.equal(elements.legacyExperimentMode.value,'hpss');
assert.equal(elements.legacyBalanceMode.value,'diagnostic');assert.equal(elements.legacyMraMode.value,'balanced');
assert.equal(elements.legacyKaseEnabled.checked,true,'AUTO KASE must remain checked in the legacy allow-at-Precision/Extreme UI even at Optimized');assert.equal(elements.legacyDualWindowEnabled.checked,true);
assert.equal(elements.legacyJointRefineEnabled.checked,true);assert.equal(elements.legacyBalanceWindows.value,'24');
// An explicit v3-only independent HPSS+Kalman snapshot must restore as the hidden Both selection, not JARS.
elements.hpssMode.value='on';elements.kalmanMode.value='on';elements.jarsMode.value='off';context.syncLegacyUiFromEngine();assert.equal(elements.legacyExperimentMode.value,'both');
// A single legacy control edit must not overwrite unrelated v3 engine policy state restored from KCP.
elements.pprMode.value='on';elements.kaseMode.value='on';elements.legacyBalanceMode.value='safe';context.syncLegacyUiToEngine('legacyBalanceMode');
assert.equal(elements.kaseMode.value,'on','editing SBD must preserve an imported forced-KASE state');assert.equal(elements.pprMode.value,'on','editing SBD must preserve PPR state');
// Only toggling the KASE checkbox itself maps the older allow setting to AUTO/OFF.
elements.legacyKaseEnabled.checked=false;context.syncLegacyUiToEngine('legacyKaseEnabled');assert.equal(elements.kaseMode.value,'off');
// UI hierarchy and ID integrity.
assert.doesNotMatch(html,/02-B\s*[—-]/,'the 02-B panel must not be present, even as hidden UI text');
const expected=['01 — 音源','02 — エンコード設定','03 — 進捗','04 — Rev.0.8.5 処理時間プロファイル','05 — Spectral Balance Diagnostics','KRM / KRM-IF Browser Tools','KRM External Reader / Stage11 JSON','06 — Rev.0.9 MRA 残渣解析レポート','07 — 出力','保存領域管理'];
let last=-1;for(const title of expected){const at=html.indexOf(title);assert.ok(at>last,`UI panel order incorrect: ${title}`);last=at;}
const settingsStart=html.indexOf('<section class="panel"><h2>02 — エンコード設定</h2>');
const settingsEnd=html.indexOf('<section class="panel"><h2>03 — 進捗</h2>');
assert.ok(settingsStart>=0&&settingsEnd>settingsStart,'settings panel boundaries missing');
for(const id of ['legacyDetailEnabled','legacyExperimentMode','legacyBalanceMode','legacyMraMode','legacyKaseEnabled','legacyDualWindowEnabled','legacyJointRefineEnabled']){const at=html.indexOf(`id="${id}"`);assert.ok(at>settingsStart&&at<settingsEnd,`${id} must remain inside 02 settings panel`);}
const allIds=[...html.matchAll(/\bid=["']([^"']+)["']/g)].map(m=>m[1]);
const dup=allIds.filter((id,i)=>allIds.indexOf(id)!==i);assert.deepEqual(dup,[],'HTML IDs must be unique');
for(const id of ['detailMode','hpssMode','kalmanMode','jarsMode','balanceMode','mraMode','kaseMode','pprMode','gpoMode','dualWindowMode'])assert.match(html,new RegExp(`<input type="hidden" id="${id}"`));
console.log('PASS: Rev.0.2.2 UI mapping, KCP-restored UI projection, panel order, and hidden internal policy state');
