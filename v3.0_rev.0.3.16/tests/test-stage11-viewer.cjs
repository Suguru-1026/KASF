'use strict';
const assert=require('node:assert/strict');
const fs=require('node:fs');const path=require('node:path');
const html=fs.readFileSync(path.join(__dirname,'..','KRM','Backend','KRM_Workbench.html'),'utf8');
const worker=fs.readFileSync(path.join(__dirname,'..','KRM','Backend','stage12-worker.js'),'utf8');
for(const id of ['stage11Viewer','s11active','s11frames','s11bins','s11channel','stage11Map','s11summary','s11Manifest'])assert.match(html,new RegExp(`id=["']${id}["']`));
assert.match(html,/function drawStage11Viewer\(preview\)/);assert.match(html,/if\(!preview\)\{ctx\.clearRect/);assert.match(html,/drawStage11Viewer\(inputPreview\)/);assert.match(html,/Stage11 Normalized JSON Viewer/);
assert.match(worker,/classCounts\.S0/);assert.match(worker,/input_manifest: m/);assert.match(worker,/preview_cells: cells/);
console.log('PASS Stage11 normalized JSON viewer panel, manifest display, grid preview and Worker metadata');
