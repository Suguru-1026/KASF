'use strict';
const assert=require('node:assert/strict');
const crypto=require('node:crypto');
const Stage11=require('../KASF/Browser/krm-external-stage11.js');
const sha256=b=>crypto.createHash('sha256').update(Buffer.from(b)).digest('hex');
const N=65536;
function verifiedFixture(signal,{rate=44100,base=null}={}){
  const count=signal.length,src=new Uint8Array(count*4),bst=new Uint8Array(count*4),sv=new DataView(src.buffer),bv=new DataView(bst.buffer);
  for(let i=0;i<count;i++){sv.setFloat32(i*4,signal[i],true);bv.setFloat32(i*4,base?base[i]:0,true);}
  return {status:'PASS',sourceData:src,baseData:bst,manifest:{
    audio:{channels:1,sample_rate_hz:rate,sample_count:count,sample_format:'ieee754_binary32_le'},
    reconstruction:{source_wav_data_sha256:sha256(src),base_wav_data_sha256:sha256(bst)},
    base_provenance:{engine:'test-fixture',normalization_policy:'none',source_wav_sample_count:count,captured_prefix_sample_count:count,canonical_kasf_export:false}
  }};
}
function silence(){return new Float32Array(N);}
function burstSignal(){
  const x=new Float32Array(N);let seed=0x51a7;
  const rand=()=>{seed=(Math.imul(seed,1664525)+1013904223)>>>0;return (seed/0x100000000)*2-1;};
  for(let i=0;i<N;i++){
    const t=i/44100;let v=0.0005*rand();
    if((t>=0.20&&t<0.48)||(t>=0.82&&t<1.10))v+=0.025*Math.sin(2*Math.PI*1500*t);
    x[i]=v;
  }
  return x;
}
let passed=0;
function test(name,fn){try{fn();passed++;console.log('PASS',name);}catch(e){console.error('FAIL',name,e);process.exitCode=1;}}
test('STFT grid dimensions and digital silence',()=>{
  const a=Stage11.analyzeSignal(new Float64Array(N));
  assert.equal(a.frameCount,125);assert.equal(a.binCount,1025);
  assert.deepEqual(a.stats.class_counts,{S0:125*1025,S1:0,S2:0,S3:0});
  assert.equal(a.regions.length,0);
});
test('intermittent tone produces retained activity regions',()=>{
  const a=Stage11.analyzeSignal(Float64Array.from(burstSignal()));
  assert.ok(a.stats.class_counts.S2+a.stats.class_counts.S3>0);
  assert.ok(a.regions.length>0);
  assert.ok(a.regions.every(r=>r.area_cells>=4&&r.duration_s>=2*Stage11.HOP/Stage11.FS));
});
test('KRM-IF v0.3 -> normalized schema 1.1',()=>{
  const v=verifiedFixture(burstSignal());
  const out=Stage11.buildNormalizedFromKrmIfV03(v,{channel:0,sha256:sha256});
  assert.equal(out.normalized.schema_version,'krm-stage11-normalized-1.1');
  assert.equal(out.normalized.input_manifest.grid_complete,true);
  assert.equal(out.normalized.input_manifest.implicit_cell_state,'S0');
  assert.equal(out.normalized.input_manifest.sample_rate,44100);
  assert.equal(Object.keys(out.normalized.cells).length,out.analysis.stats.cells-out.analysis.stats.class_counts.S0);
  assert.equal(out.normalized.stage11_reproduction.candidate_region_count,out.analysis.regions.length);
  assert.ok(Stage11.stringifyNormalized(out.normalized).startsWith('{'));
});
test('KRM-IF v0.2 integer residual -> normalized schema 1.1',()=>{
  const x=burstSignal(),residual=Array.from(x,v=>Math.round(v*32768));
  const verified={ok:true,residual:[residual],manifest:{container_revision:'prototype-0.2',audio:{channels:1,sample_rate_hz:44100,sample_count:N,sample_width_bytes:2,sample_format:'signed_integer_pcm'},base_provenance:{engine:'KASF05_Reader.render',quantizer:'KRM-PROTO-PCM-Q-v1',canonical_kasf_export:false},reconstruction:{source_pcm_sha256:'a'.repeat(64),base_pcm_sha256:'b'.repeat(64)}}};
  const out=Stage11.buildNormalizedFromKrmIfV02(verified,{channel:0,sha256});
  assert.equal(out.normalized.schema_version,'krm-stage11-normalized-1.1');
  assert.equal(out.normalized.stage11_reproduction.source_format,'KRM-IF-v0.2-signed-integer-pcm-16');
  assert.ok(out.analysis.stats.class_counts.S2+out.analysis.stats.class_counts.S3>0);
});
test('KRM-IF v0.1 integer residual -> normalized schema 1.1',()=>{
  const x=burstSignal(),residual=Array.from(x,v=>Math.round(v*32768));
  const verified={ok:true,residual:[residual],manifest:{container_revision:'prototype-0.1',audio:{channels:1,sample_rate_hz:44100,sample_count:N,sample_width_bytes:2,sample_format:'signed_integer_pcm'},base_provenance:{engine:'legacy-reader',canonical_kasf_export:false},reconstruction:{source_pcm_sha256:'c'.repeat(64),base_pcm_sha256:'d'.repeat(64)}}};
  const out=Stage11.buildNormalizedFromKrmIfV02(verified,{channel:0,sha256});
  assert.equal(out.normalized.schema_version,'krm-stage11-normalized-1.1');
  assert.equal(out.normalized.stage11_reproduction.source_format,'KRM-IF-v0.1-signed-integer-pcm-16');
});
test('rejects sample rate other than canonical 44.1 kHz',()=>{
  assert.throws(()=>Stage11.buildNormalizedFromKrmIfV03(verifiedFixture(silence(),{rate:48000}),{sha256}),/fixed sample rate/);
});
test('rejects non-finite residuals',()=>{
  const x=silence();x[100]=NaN;
  assert.throws(()=>Stage11.buildNormalizedFromKrmIfV03(verifiedFixture(x),{sha256}),/non-finite/);
});
test('rejects insufficient samples',()=>{
  assert.throws(()=>Stage11.analyzeSignal(new Float64Array(2047)),/at least 2048/);
});
test('rejects unverified KRM-IF result',()=>{
  assert.throws(()=>Stage11.buildNormalizedFromKrmIfV03({status:'FAIL'},{sha256}),/verified KRM-IF/);
});
console.log(`\n${passed}/9 Stage11 browser tests PASS`);
