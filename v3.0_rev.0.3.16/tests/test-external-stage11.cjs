'use strict';
const assert=require('node:assert/strict');
const crypto=require('node:crypto');
const zlib=require('node:zlib');
const Stage11=require('../KASF/Browser/krm-external-stage11.js');
const Import=global.KRM_EXTERNAL_IMPORT, KRMIF=global.KRM_IF_V03, KRM=global.KRM_V1;
const sha=b=>crypto.createHash('sha256').update(Buffer.from(b)).digest('hex');
function makeWavFloat(samples,rate=44100){const raw=Buffer.alloc(samples.length*4);samples.forEach((x,i)=>raw.writeFloatLE(x,i*4));const out=Buffer.alloc(44+raw.length);out.write('RIFF',0);out.writeUInt32LE(out.length-8,4);out.write('WAVEfmt ',8);out.writeUInt32LE(16,16);out.writeUInt16LE(3,20);out.writeUInt16LE(1,22);out.writeUInt32LE(rate,24);out.writeUInt32LE(rate*4,28);out.writeUInt16LE(4,32);out.writeUInt16LE(32,34);out.write('data',36);out.writeUInt32LE(raw.length,40);raw.copy(out,44);return out;}
function makeWavInt16(samples,rate=44100){const raw=Buffer.alloc(samples.length*2);samples.forEach((x,i)=>raw.writeInt16LE(x,i*2));const out=Buffer.alloc(44+raw.length);out.write('RIFF',0);out.writeUInt32LE(out.length-8,4);out.write('WAVEfmt ',8);out.writeUInt32LE(16,16);out.writeUInt16LE(1,20);out.writeUInt16LE(1,22);out.writeUInt32LE(rate,24);out.writeUInt32LE(rate*2,28);out.writeUInt16LE(2,32);out.writeUInt16LE(16,34);out.write('data',36);out.writeUInt32LE(raw.length,40);raw.copy(out,44);return out;}
const tests=[];function test(name,fn){tests.push([name,fn]);}
// The KASF body parser is supplied by the host page's KASF_CHUNKS implementation.
global.KASF_CHUNKS={parseBody(body,ch,frames){const v=new DataView(body.buffer,body.byteOffset,body.byteLength),layout=[];let p=0;for(let m=0;m<frames;m++){const row=[];for(let c=0;c<ch;c++){const n=Number(v.getBigUint64(p,true));row.push({offset:p});p+=8+n*6;}layout.push(row);}if(p!==body.length)throw Error('bad body');return layout;}};
global.KASF05_Reader={parameters(rate,duration){return {rate,duration};},render(frames,ch,opt,start,count){return new Float64Array(count);}};
test('WAV Float32 parser and KASF header/body parser',()=>{
 const wav=Import.parseWav(makeWavFloat(new Float32Array(65536).fill(.1)));assert.equal(wav.rate,44100);assert.equal(wav.channels,1);assert.equal(wav.count,65536);
 const frames=300,body=Buffer.alloc(frames*8);for(let i=0;i<frames;i++)body.writeBigUInt64LE(0n,i*8);const file=Buffer.alloc(32+body.length);file.write('KASF',0);file.writeUInt32LE(1,4);file.writeBigUInt64LE(1n,8);file.writeBigUInt64LE(BigInt(frames),16);file.writeDoubleLE(.01,24);body.copy(file,32);
 const parsed=Import.parseKasf(file);assert.equal(parsed.channels,1);assert.equal(parsed.frameCount,frames);assert.equal(parsed.frames.length,parsed.decodedFrameCount);assert.ok(parsed.decodedFrameCount<=frames);
});
test('KASF + original WAV -> normalized Stage11 JSON',()=>{
 const samples=new Float32Array(65536);for(let i=0;i<samples.length;i++){const t=i/44100;samples[i]=.1*Math.sin(2*Math.PI*1000*t);}
 const wav=Import.parseWav(makeWavFloat(samples));const frames=300,body=Buffer.alloc(frames*8);for(let i=0;i<frames;i++)body.writeBigUInt64LE(0n,i*8);const file=Buffer.alloc(32+body.length);file.write('KASF',0);file.writeUInt32LE(1,4);file.writeBigUInt64LE(1n,8);file.writeBigUInt64LE(BigInt(frames),16);file.writeDoubleLE(.01,24);body.copy(file,32);
 const kasf=Import.parseKasf(file),built=Import.buildFromKasf(kasf,wav,0);assert.equal(built.normalized.schema_version,'krm-stage11-normalized-1.1');assert.equal(built.normalized.input_manifest.canonical_kasf_export,false);assert.equal(built.normalized.input_manifest.source_sample_count,65536);
});
test('KRM-IF v0.3 original WAV prefix match',()=>{
 const count=4096,src=Float32Array.from({length:count},(_,i)=>Math.sin(i*.03)*.1),base=Float32Array.from({length:count},(_,i)=>Math.cos(i*.02)*.05),sw=makeWavFloat(src),bw=makeWavFloat(base);
 const cap=KRMIF.captureWavBytes(new Uint8Array(sw),new Uint8Array(bw));const verified=KRMIF.verifyContainer(cap.parsed);const wav=Import.parseWav(sw);const check=Import.validateWavAgainstKrmi(verified,'0.3',wav);assert.equal(check.status,'PASS');
});

test('KRM-IF v0.3 Float32 capture and restore preserve exact sample-data bytes',()=>{
 const count=4096,src=new Float32Array(count),base=new Float32Array(count);
 for(let i=0;i<count;i++){src[i]=i===0?-0:(i===1?Math.fround(1.401298464324817e-45):Math.fround(Math.sin(i*.013)*.2));base[i]=i===0?0:Math.fround(Math.cos(i*.017)*.07);}
 const sw=makeWavFloat(src),bw=makeWavFloat(base),captured=KRMIF.captureWavBytes(new Uint8Array(sw),new Uint8Array(bw));
 const parsed=KRMIF.parseContainer(captured.container),verified=KRMIF.verifyContainer(parsed),restored=KRMIF.restoreWav(verified),restoredSpec=KRMIF.parseFloat32Wav(restored),sourceSpec=KRMIF.parseFloat32Wav(sw);
 assert.equal(parsed.minor,3);assert.equal(verified.status,'PASS');
 assert.deepEqual(Buffer.from(restored.subarray(restoredSpec.offset,restoredSpec.offset+restoredSpec.size)),Buffer.from(sw.subarray(sourceSpec.offset,sourceSpec.offset+sourceSpec.size)));
 console.log('PASS KRM-IF v0.3 Float32 Source/Base XOR capture, digest verification and bit-exact WAV sample-data restore');
});

test('KRM-IF v0.2 integer PCM original WAV prefix match',async()=>{
 const count=4096,raw=Buffer.alloc(count*2);for(let i=0;i<count;i++)raw.writeInt16LE(Math.round(Math.sin(i*.03)*8000),i*2);
 const wavFile=Buffer.alloc(44+raw.length);wavFile.write('RIFF',0);wavFile.writeUInt32LE(wavFile.length-8,4);wavFile.write('WAVEfmt ',8);wavFile.writeUInt32LE(16,16);wavFile.writeUInt16LE(1,20);wavFile.writeUInt16LE(1,22);wavFile.writeUInt32LE(44100,24);wavFile.writeUInt32LE(88200,28);wavFile.writeUInt16LE(2,32);wavFile.writeUInt16LE(16,34);wavFile.write('data',36);wavFile.writeUInt32LE(raw.length,40);raw.copy(wavFile,44);
 const wavMeta={format:1,bitsPerSample:16,sampleRate:44100,numberOfChannels:1,length:count,blockAlign:2,offset:44};
 const frameCount=30,body=Buffer.alloc(frameCount*8);for(let i=0;i<frameCount;i++)body.writeBigUInt64LE(0n,i*8);
 const oldReader=global.KASF05_Reader;global.KASF05_Reader={parameters(rate,duration){return {rate,duration};},render(frames,ch,opt,start,n){return new Float64Array(n);}};
 try{const out=await KRM.runTrial({file:new Blob([wavFile]),wav:wavMeta,body:new Uint8Array(body),frameCount,rate:44100,frameDuration:.05,reader:global.KASF05_Reader});const parsed=KRM.parseContainer(out.container),verified=KRM.verifyContainer(parsed),decoded=Import.parseWav(wavFile),check=Import.validateWavAgainstKrmi(verified,'0.2',decoded);assert.equal(check.status,'PASS');}
 finally{global.KASF05_Reader=oldReader;}
});

 

test('KRM-IF v0.3 validates full WAV capture beyond 65,536 samples and builds segmented full-range JSON',async()=>{
 const count=120000,src=Float32Array.from({length:count},(_,i)=>Math.sin(i*.031)*.08),base=Float32Array.from({length:count},(_,i)=>Math.sin(i*.029)*.03),sw=makeWavFloat(src),bw=makeWavFloat(base);
 const cap=KRMIF.captureWavBytes(new Uint8Array(sw),new Uint8Array(bw)),verified=KRMIF.verifyContainer(cap.parsed),wav=Import.parseWav(sw);
 assert.equal(wav.capturedCount,65536);assert.equal(wav.count,count);
 assert.equal(Import.validateWavAgainstKrmi(verified,'0.3',wav).status,'PASS');
 const canonical=Stage11.buildNormalizedFromKrmIfV03(verified,{channel:0,sha256:KRM.sha256});
 assert.equal(canonical.sourceSampleCount,65536,'canonical profile must remain a 65,536-sample prefix for long v0.3 input');
 assert.equal(canonical.normalized.input_manifest.captured_prefix_sample_count,65536);
 const out=await Stage11.buildSegmentedFromKrmIfV03(verified,{channel:0,segmentSeconds:2});
 const data=JSON.parse(zlib.gunzipSync(Buffer.from(await out.blob.arrayBuffer())).toString('utf8'));
 assert.equal(data.input_manifest.source_sample_count,count);
 assert.equal(data.input_manifest.original_wav_match_status,'PASS');
 assert.equal(data.input_manifest.input_kind,'krmi_v0.3_plus_original_wav');
 assert.ok(data.input_manifest.frame_count>100);
 console.log('PASS KRM-IF v0.3 canonical 65,536 prefix + full-capture (>65,536) WAV match + segmented Stage11 gzip');
});

test('KASF v1 indexed Reader path builds segmented full-range Stage11 JSON',async()=>{
 const count=100000,samples=Float32Array.from({length:count},(_,i)=>.03*Math.sin(2*Math.PI*900*i/44100)),wavFile=makeWavFloat(samples),wav=Import.parseWav(wavFile);
 const frames=500,body=Buffer.alloc(frames*8);for(let i=0;i<frames;i++)body.writeBigUInt64LE(0n,i*8);
 const file=Buffer.alloc(32+body.length);file.write('KASF',0);file.writeUInt32LE(1,4);file.writeBigUInt64LE(1n,8);file.writeBigUInt64LE(BigInt(frames),16);file.writeDoubleLE(.01,24);body.copy(file,32);
 const index=Import.parseKasfIndex(file),oldReader=global.KASF05_Reader;
 global.KASF05_Reader={parameters(rate,duration){return {rate,duration};},render(frames,ch,opt,start,end){return new Float64Array(end-start);}};
 try{
  const out=await Import.buildSegmentedFromKasf(index,wav,0,{segmentSeconds:2});
  const data=JSON.parse(zlib.gunzipSync(Buffer.from(await out.blob.arrayBuffer())).toString('utf8'));
  assert.equal(data.input_manifest.source_sample_count,count);
  assert.equal(data.input_manifest.input_kind,'kasf_v1_plus_original_wav');
  assert.match(data.input_manifest.original_wav_match_status,/GEOMETRY_AND_COVERAGE_PASS/);
  assert.equal(data.input_manifest.canonical_kasf_export,false);
  console.log('PASS KASF indexed Reader full-range Stage11 gzip');
 }finally{global.KASF05_Reader=oldReader;}
});


test('KRM-IF v0.2 actual container path is fully processed within its 65,536-sample Trial cap',async()=>{
 const count=4096,raw=Buffer.alloc(count*2);for(let i=0;i<count;i++)raw.writeInt16LE(Math.round(Math.sin(i*.03)*8000),i*2);
 const wavFile=Buffer.alloc(44+raw.length);wavFile.write('RIFF',0);wavFile.writeUInt32LE(wavFile.length-8,4);wavFile.write('WAVEfmt ',8);wavFile.writeUInt32LE(16,16);wavFile.writeUInt16LE(1,20);wavFile.writeUInt16LE(1,22);wavFile.writeUInt32LE(44100,24);wavFile.writeUInt32LE(88200,28);wavFile.writeUInt16LE(2,32);wavFile.writeUInt16LE(16,34);wavFile.write('data',36);wavFile.writeUInt32LE(raw.length,40);raw.copy(wavFile,44);
 const wavMeta={format:1,bitsPerSample:16,sampleRate:44100,numberOfChannels:1,length:count,blockAlign:2,offset:44};
 const frameCount=30,body=Buffer.alloc(frameCount*8);for(let i=0;i<frameCount;i++)body.writeBigUInt64LE(0n,i*8);
 const oldReader=global.KASF05_Reader;global.KASF05_Reader={parameters(rate,duration){return {rate,duration};},render(frames,ch,opt,start,n){return new Float64Array(n);}};
 try{
  const out=await KRM.runTrial({file:new Blob([wavFile]),wav:wavMeta,body:new Uint8Array(body),frameCount,rate:44100,frameDuration:.05,reader:global.KASF05_Reader});
  const parsed=KRM.parseContainer(out.container),verified=KRM.verifyContainer(parsed),decoded=Import.parseWav(wavFile);
  assert.equal(Import.validateWavAgainstKrmi(verified,'0.2',decoded).status,'PASS');
  const stage=await Stage11.buildSegmentedFromKrmIfV02(verified,{channel:0,segmentSeconds:2});
  const data=JSON.parse(zlib.gunzipSync(Buffer.from(await stage.blob.arrayBuffer())).toString('utf8'));
  assert.equal(data.input_manifest.source_sample_count,count);
  assert.equal(data.input_manifest.input_kind,'krmi_v0.2_plus_original_wav');
  assert.equal(data.input_manifest.original_wav_match_status,'PASS');
 } finally {global.KASF05_Reader=oldReader;}
 // The legacy in-memory parser API retains a 65,536-sample guard; the actual browser UI now routes v0.1/v0.2 through openFileStream().
 for(const minor of [1,2]){
  const manifest={format:'KRM-IF',container_revision:`prototype-0.${minor}`,audio:{channels:1,sample_rate_hz:44100,sample_count:65537,sample_width_bytes:2,sample_format:'signed_integer_pcm'},container:{chunk_samples_per_channel:65536,block_count:2,payload_encoding:'signed_int64_little_endian_channel_planar',compression:'none'},reconstruction:{source_pcm_sha256:'a'.repeat(64),base_pcm_sha256:'b'.repeat(64),base_payload_sha256:'c'.repeat(64),residual_payload_sha256:'d'.repeat(64)}};
  const json=Buffer.from(JSON.stringify(manifest)),header=Buffer.alloc(16+json.length);Buffer.from([0x4b,0x52,0x4d,0x49,0x46,0x0d,0x0a,0x1a]).copy(header,0);header.writeUInt16LE(0,8);header.writeUInt16LE(minor,10);header.writeUInt32LE(json.length,12);json.copy(header,16);
  assert.throws(()=>KRM.parseContainer(header),/KRM-IF dimensions invalid/);
 }
 console.log('PASS KRM-IF v0.2 legacy in-memory API guard; streamed external UI path is tested separately');
});

(async()=>{for(const [name,fn] of tests){try{await fn();console.log('PASS',name);}catch(e){console.error('FAIL',name,e);process.exitCode=1;}}console.log('External Stage11 bridge tests complete');})();
