'use strict';
const assert=require('node:assert/strict');
const fs=require('node:fs');
const path=require('node:path');
const vm=require('node:vm');
const {webcrypto}=require('node:crypto');
vm.runInThisContext(fs.readFileSync(path.join(__dirname,'..','KRM','krm-browser.js'),'utf8'));
const html=fs.readFileSync(path.join(__dirname,'..','KASF-v3.0-Rev0.2.16.html'),'utf8');
assert.match(html,/<script src=\"KRM\/krm-browser\.js\"><\/script>/,'KRM browser module must be wired into the main HTML');
assert.ok(fs.existsSync(path.join(__dirname,'..','KRM','Backend','KRM_Workbench.html')),'KRM Workbench link target must exist');
function makeWav(channels,rate,bits,count,fn){
 const width=bits/8,align=channels*width,data=new Uint8Array(count*align),view=new DataView(data.buffer);let p=0;
 for(let i=0;i<count;i++)for(let ch=0;ch<channels;ch++){const x=fn(i,ch);if(bits===8)data[p++]=x+128;else if(bits===16){view.setInt16(p,x,true);p+=2;}else if(bits===24){const z=x<0?x+0x1000000:x;data[p++]=z&255;data[p++]=(z>>>8)&255;data[p++]=(z>>>16)&255;}else{view.setInt32(p,x,true);p+=4;}}
 const h=new Uint8Array(44),v=new DataView(h.buffer),put=(o,s)=>{for(let i=0;i<s.length;i++)h[o+i]=s.charCodeAt(i);};
 put(0,'RIFF');v.setUint32(4,36+data.length,true);put(8,'WAVE');put(12,'fmt ');v.setUint32(16,16,true);v.setUint16(20,1,true);v.setUint16(22,channels,true);v.setUint32(24,rate,true);v.setUint32(28,rate*align,true);v.setUint16(32,align,true);v.setUint16(34,bits,true);put(36,'data');v.setUint32(40,data.length,true);return new Blob([h,data]);
}
(async()=>{
 let interoperabilityFile=null;
 for(const bits of [8,16,24,32]){
  const max=2**(bits-1)-1,source=makeWav(2,44100,bits,2048,(i,c)=>Math.round(Math.sin(i*.031+c)*max*.37)),base=makeWav(2,44100,bits,2048,(i,c)=>Math.round(Math.sin(i*.027+c)*max*.29));
  const captured=await KRM_BROWSER_TRIAL.capture(await source.arrayBuffer(),await base.arrayBuffer(),{origin:'test',canonical_kasf_export:false});
  const verified=await KRM_BROWSER_TRIAL.verify(captured.blob);assert.equal(verified.verified,true);assert.equal(verified.count,2048);assert.equal(verified.channels,2);
  const restored=KRM_BROWSER_TRIAL.restoredWav(verified),a=new Uint8Array(await source.arrayBuffer()),b=new Uint8Array(await restored.arrayBuffer());assert.equal(a.length,b.length);assert.deepEqual(b.slice(44),a.slice(44));
  if(bits===16)interoperabilityFile=Buffer.from(await captured.blob.arrayBuffer());
 }
 const source=makeWav(1,48000,16,100,()=>0),mismatch=makeWav(1,44100,16,100,()=>0);
 const sourceBuffer=await source.arrayBuffer(),mismatchBuffer=await mismatch.arrayBuffer();await assert.rejects(()=>KRM_BROWSER_TRIAL.capture(sourceBuffer,mismatchBuffer),/不一致/);
 const good=makeWav(1,44100,16,100,i=>i-50),base=makeWav(1,44100,16,100,i=>Math.floor(i/2));
 const c=await KRM_BROWSER_TRIAL.capture(await good.arrayBuffer(),await base.arrayBuffer());const damaged=new Uint8Array(await c.blob.arrayBuffer());damaged[damaged.length-1]^=1;await assert.rejects(()=>KRM_BROWSER_TRIAL.verify(new Blob([damaged])),/CRC-32C/);
 await assert.rejects(()=>KRM_BROWSER_TRIAL.verify({size:KRM_BROWSER_TRIAL.maxBytes+1,arrayBuffer:async()=>{throw Error('must not read oversized file');}}),/上限48MiB/);
 const output=process.env.KRM_BROWSER_TEST_OUTPUT;if(output&&interoperabilityFile)fs.writeFileSync(output,interoperabilityFile);
 console.log('KRM Browser Trial: PCM 8/16/24/32 roundtrip PASS; mismatch rejection PASS; CRC corruption rejection PASS.');
})().catch(e=>{console.error(e);process.exit(1);});
