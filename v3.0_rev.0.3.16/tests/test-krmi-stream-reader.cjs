'use strict';
const assert=require('node:assert/strict');
const crypto=require('node:crypto');
const zlib=require('node:zlib');
const Stage11=require('../KASF/Browser/krm-external-stage11.js');
const Import=global.KRM_EXTERNAL_IMPORT, KRM=global.KRM_V1;
const sha=b=>crypto.createHash('sha256').update(Buffer.from(b)).digest('hex');
function writeSigned(buf,offset,value,width){
 if(width===1)buf.writeUInt8(value+128,offset);
 else if(width===2)buf.writeInt16LE(value,offset);
 else if(width===3){let x=value<0?value+0x1000000:value;buf[offset]=x&255;buf[offset+1]=(x>>>8)&255;buf[offset+2]=(x>>>16)&255;}
 else if(width===4)buf.writeInt32LE(value,offset);
}
function canonicalPcm(channels,width){
 const count=channels[0].length,out=Buffer.alloc(count*channels.length*width);let p=0;
 for(let i=0;i<count;i++)for(let ch=0;ch<channels.length;ch++){writeSigned(out,p,channels[ch][i],width);p+=width;}
 return out;
}
function makeWav(channels,width){
 const count=channels[0].length,raw=Buffer.alloc(count*channels.length*width);let p=0;
 for(let i=0;i<count;i++)for(let ch=0;ch<channels.length;ch++){writeSigned(raw,p,channels[ch][i],width);p+=width;}
 const align=channels.length*width,out=Buffer.alloc(44+raw.length);out.write('RIFF',0);out.writeUInt32LE(out.length-8,4);out.write('WAVEfmt ',8);out.writeUInt32LE(16,16);out.writeUInt16LE(1,20);out.writeUInt16LE(channels.length,22);out.writeUInt32LE(44100,24);out.writeUInt32LE(44100*align,28);out.writeUInt16LE(align,32);out.writeUInt16LE(width*8,34);out.write('data',36);out.writeUInt32LE(raw.length,40);raw.copy(out,44);return out;
}
function makeKrmi(channels,minor=2,width=2,chunkSamples=32768){
 const count=channels[0].length,base=channels.map(ch=>ch.map(x=>Math.trunc(x*.25))),res=channels.map((ch,c)=>ch.map((x,i)=>x-base[c][i]));
 const baseRaw=canonicalPcm(base,width),sourceRaw=canonicalPcm(channels,width),basePayloadParts=[],resPayloadParts=[],blockParts=[];
 const blocks=Math.ceil(count/chunkSamples);
 for(let bi=0,start=0;start<count;bi++,start+=chunkSamples){
  const n=Math.min(chunkSamples,count-start),bp=Buffer.alloc(channels.length*n*8),rp=Buffer.alloc(channels.length*n*8);
  for(let ch=0;ch<channels.length;ch++)for(let i=0;i<n;i++){const off=(ch*n+i)*8;bp.writeBigInt64LE(BigInt(base[ch][start+i]),off);rp.writeBigInt64LE(BigInt(res[ch][start+i]),off);}
  basePayloadParts.push(bp);resPayloadParts.push(rp);
  const bh=Buffer.alloc(40);bh.write('BLK1',0);bh.writeUInt32LE(bi,4);bh.writeBigUInt64LE(BigInt(start),8);bh.writeUInt32LE(n,16);bh.writeUInt16LE(channels.length,20);bh.writeUInt16LE(0,22);bh.writeUInt32LE(bp.length,24);bh.writeUInt32LE(rp.length,28);bh.writeUInt32LE(KRM.crc32c(bp),32);bh.writeUInt32LE(KRM.crc32c(rp),36);blockParts.push(bh,bp,rp);
 }
 const basePayload=Buffer.concat(basePayloadParts),resPayload=Buffer.concat(resPayloadParts);
 const manifest={format:'KRM-IF',container_revision:`prototype-0.${minor}`,created_by:'test fixture',base_provenance:{engine:'test fixture',canonical_kasf_export:false,source_wav_sample_count:count},audio:{channels:channels.length,sample_rate_hz:44100,sample_count:count,sample_width_bytes:width,sample_format:'signed_integer_pcm',wav_pcm8_storage:'unsigned_on_disk_centered_to_signed_in_memory'},container:{chunk_samples_per_channel:chunkSamples,block_count:blocks,payload_encoding:'signed_int64_little_endian_channel_planar',compression:'none',block_integrity:'CRC-32C'},reconstruction:{equation:'source_pcm = base_pcm + residual_pcm',source_pcm_sha256:sha(sourceRaw),base_pcm_sha256:sha(baseRaw)}};
 if(minor>=2){manifest.reconstruction.base_payload_sha256=sha(basePayload);manifest.reconstruction.residual_payload_sha256=sha(resPayload);}
 const json=Buffer.from(JSON.stringify(manifest)),header=Buffer.alloc(16);Buffer.from([0x4b,0x52,0x4d,0x49,0x46,0x0d,0x0a,0x1a]).copy(header,0);header.writeUInt16LE(0,8);header.writeUInt16LE(minor,10);header.writeUInt32LE(json.length,12);
 return {file:new Blob([header,json,...blockParts]),manifest,base,res,channels};
}
async function main(){
 for(const minor of [1,2]){
  const count=100000,samples=[Array.from({length:count},(_,i)=>Math.round(Math.sin(i*.027)*12000+Math.sin(i*.0031)*1200))],wavBytes=makeWav(samples,2),wav=await Import.parseWavFile(new Blob([wavBytes]));
  assert.equal(wav.count,count);assert.equal(wav.channels,1);assert.equal(wav.width,2);assert.equal(wav.bytes,undefined);assert.equal(wav.samples,undefined);
  const fixture=makeKrmi(samples,minor,2),verified=await KRM.openFileStream(fixture.file,wav);
  assert.equal(verified.ok,true);assert.equal(verified.streamed,true);assert.equal(verified.blocks.length,4);assert.equal(verified.manifest.audio.sample_count,count);
  const range=await verified.readResidualRange(0,32000,70000);for(let i=0;i<range.length;i++)assert.equal(range[i],fixture.res[0][32000+i]);
  const canonical=await Stage11.buildNormalizedFromKrmIfV02Stream(verified,{channel:0,sha256:KRM.sha256});
  assert.equal(canonical.sourceSampleCount,65536);assert.equal(canonical.normalized.input_manifest.captured_prefix_sample_count,65536);assert.equal(canonical.normalized.input_manifest.original_wav_match_status,'PASS');
  const segmented=await Stage11.buildSegmentedFromKrmIfV02Stream(verified,{channel:0,segmentSeconds:2});
  const json=JSON.parse(zlib.gunzipSync(Buffer.from(await segmented.blob.arrayBuffer())).toString('utf8'));
  assert.equal(json.input_manifest.source_sample_count,count);assert.equal(json.input_manifest.source_file_sample_count,count);assert.equal(json.input_manifest.input_kind,`krmi_v0.${minor}_plus_original_wav`);assert.equal(json.input_manifest.streamed_container_verification,true);assert.equal(json.input_manifest.original_wav_match_status,'PASS');assert.ok(json.input_manifest.frame_count>100);
  console.log(`PASS KRM-IF v0.${minor} streamed multi-block verification, full-range residual access, canonical prefix and segmented Stage11`);
 }
 // PCM8 / 24-bit / 32-bit and two-channel interleaving/planar payload coverage.
 for(const width of [1,3,4]){
  const max=2**(width*8-1)-1,count=6000;
  const channels=[0,1].map(ch=>Array.from({length:count},(_,i)=>Math.round(Math.sin(i*(.011+ch*.003))*max*.65)));
  const fixture=makeKrmi(channels,2,width,2048),wav=await Import.parseWavFile(new Blob([makeWav(channels,width)])),verified=await KRM.openFileStream(fixture.file,wav);
  assert.equal(verified.blocks.length,3);for(const ch of [0,1]){const got=await verified.readResidualRange(ch,1800,5200);for(let i=0;i<got.length;i++)assert.equal(got[i],fixture.res[ch][1800+i]);}
  console.log(`PASS streamed KRM-IF v0.2 PCM${width*8} stereo WAV comparison and channel range read`);
 }
 // Corrupt the WAV after parsing the RIFF metadata: sample-wise source comparison must reject it.
 const samples=[Array.from({length:90000},(_,i)=>Math.round(Math.sin(i*.02)*9000))],fixture=makeKrmi(samples,2,2),wavBytes=makeWav(samples,2);wavBytes[44+1234*2]^=1;const wav=await Import.parseWavFile(new Blob([wavBytes]));
 await assert.rejects(()=>KRM.openFileStream(fixture.file,wav),/Original WAV PCM differs|Source PCM SHA-256/);
 // Corrupt a block payload without updating the block CRC.
 const bad=makeKrmi(samples,2,2),all=Buffer.from(await bad.file.arrayBuffer());const manifestLength=all.readUInt32LE(12),payloadStart=16+manifestLength+40;all[payloadStart+3]^=0x40;
 const badFile=new Blob([all]),cleanWav=await Import.parseWavFile(new Blob([makeWav(samples,2)]));
 await assert.rejects(()=>KRM.openFileStream(badFile,cleanWav),/CRC-32C mismatch/);
 console.log('PASS streamed importer rejects mismatched original WAV and corrupted block CRC');
}
// Static integration guard: the main UI routes legacy v0.1/v0.2 imports
// to the streamed verifier and full-range segmented Stage11 provider.
const html=require('node:fs').readFileSync(require('node:path').join(__dirname,'..','KASF-v3.0-Rev0.2.16.html'),'utf8');
assert.match(html,/major===0&&\(minor===1\|\|minor===2\)/);
assert.match(html,/KRM_V1\.openFileStream\(cf,wav/);
assert.match(html,/buildSegmentedFromKrmIfV02Stream\(imported\.verified/);
assert.match(html,/buildNormalizedFromKrmIfV02Stream\(imported\.verified/);
console.log('PASS main KASF UI routes external KRM-IF v0.1/v0.2 through streamed import and Stage11 builders');
main().catch(e=>{console.error(e);process.exitCode=1;});
