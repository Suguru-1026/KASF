'use strict';
const assert=require('node:assert/strict');
const fs=require('node:fs');
const vm=require('node:vm');
const html=fs.readFileSync('KRM/Backend/KRM_Workbench.html','utf8');
const scripts=[...html.matchAll(/<script\b[^>]*>([\s\S]*?)<\/script>/gi)].map(m=>m[1]).filter(s=>s.trim());
assert.ok(scripts.length>0,'Workbench inline script must exist');
for(const script of scripts)new vm.Script(script,{filename:'KRM_Workbench.inline.js'});
assert.match(html,/accept="\.json,\.json\.gz,application\/json,application\/gzip"/);
assert.match(html,/new DecompressionStream\('gzip'\)/);
assert.match(html,/\.json\.gz/);
(async()=>{
  const payload=JSON.stringify({schema_version:'krm-stage11-normalized-1.1',input_manifest:{grid_complete:true,implicit_cell_state:'S0'},cells:{}});
  const compressed=await new Response(new Blob([payload]).stream().pipeThrough(new CompressionStream('gzip'))).blob();
  const decoded=await new Response(compressed.stream().pipeThrough(new DecompressionStream('gzip'))).text();
  assert.equal(decoded,payload);
  assert.equal(JSON.parse(decoded).schema_version,'krm-stage11-normalized-1.1');
  console.log(`PASS Stage12 Workbench gzip input / ${scripts.length} inline script(s) parse / gzip roundtrip ${compressed.size} bytes`);
})().catch(error=>{console.error(error);process.exitCode=1;});
