'use strict';
const assert=require('node:assert/strict');
const fs=require('node:fs');
const vm=require('node:vm');
const html=fs.readFileSync(process.argv[2]||'KASF-v3.0-Rev0.2.16.html','utf8');
const marker='/* KASF Rev0.5 — exact KASF v1 local (pre global peak normalization) synthesis. */';
const begin=html.indexOf(marker);
assert.notEqual(begin,-1,'actual KASF05 Reader source marker must exist');
const endMarker="})(typeof self!=='undefined'?self:globalThis);";
const end=html.indexOf(endMarker,begin);
assert.notEqual(end,-1,'actual KASF05 Reader IIFE end must exist');
const source=html.slice(begin,end+endMarker.length);
const context={
  KASF_TVS:{quantizedComponent(c){
    const tau=2*Math.PI,wrap=x=>{x%=tau;if(x<0)x+=tau;return x;};
    const qf=Math.min(0xffffff,Math.max(0,Math.round(c.frequency/96000*0xffffff)));
    const qa=Math.min(0x3fff,Math.max(0,Math.round(c.amplitude*0x3fff)));
    const qp=Math.min(1023,Math.max(0,Math.round(wrap(c.phase)/tau*1024)));
    return {frequency:qf/0xffffff*96000,amplitude:qa/0x3fff,phase:qp*tau/1024};
  }}
};
context.globalThis=context;
vm.runInNewContext(source,context,{timeout:10000});
const Reader=context.KASF05_Reader;
assert.equal(typeof Reader?.render,'function','actual KASF05_Reader.render must be loaded');
const rate=44100,duration=.01,params=Reader.parameters(rate,duration),N=params.N,H=params.H;
const frameCount=510,sampleCount=(frameCount-1)*H+N-137;
const frames=Array.from({length:frameCount},(_,m)=>[Array.from({length:1+(m%3)},(_,k)=>({
  frequency:180+((m*37+k*113)%7000),
  amplitude:.01+((m*17+k*11)%40)/1000,
  phase:((m*19+k*73)%1024)*2*Math.PI/1024
}))]);
const whole=Reader.render(frames,0,params,0,sampleCount,1);
assert.equal(whole.length,sampleCount);
const segmentFrames=Math.floor(2*rate/512);
let maxDiff=0,covered=0,segments=0;
for(let firstFrame=0;firstFrame<1+Math.floor((sampleCount-2048)/512);firstFrame+=segmentFrames){
  const framesThis=Math.min(segmentFrames,1+Math.floor((sampleCount-2048)/512)-firstFrame);
  const start=firstFrame*512,end=start+(framesThis-1)*512+2048;
  const first=Math.max(0,Math.floor((start-N+1)/H));
  const last=Math.min(frameCount-1,Math.floor((end-1)/H));
  const slice=frames.slice(first,last+1);
  const local=Reader.render(slice,0,params,start-first*H,end-first*H,1);
  assert.equal(local.length,end-start);
  for(let i=0;i<local.length;i++)maxDiff=Math.max(maxDiff,Math.abs(local[i]-whole[start+i]));
  covered+=local.length;segments++;
}
assert.ok(maxDiff<1e-12,`segmented Reader output must equal the full render; maxDiff=${maxDiff}`);
assert.ok(segments>1);
console.log(`PASS actual KASF05_Reader.render segmented/full parity / ${segments} segments / maxAbsDiff=${maxDiff}`);
