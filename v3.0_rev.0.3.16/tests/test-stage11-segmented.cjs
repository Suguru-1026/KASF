'use strict';
const assert=require('node:assert/strict');
const zlib=require('node:zlib');
const Stage11=require('../KASF/Browser/krm-external-stage11.js');

(async()=>{
  const sampleCount=180000,signal=new Float64Array(sampleCount);
  for(let i=0;i<sampleCount;i++){
    const t=i/44100;
    const burst=((t>=0.7&&t<1.4)||(t>=2.5&&t<3.2));
    signal[i]=0.0005*Math.sin(2*Math.PI*173*t)+(burst?0.04*Math.sin(2*Math.PI*1500*t):0);
  }
  const segmentSeconds=2,segmentFrames=Math.floor(segmentSeconds*44100/512);
  const result=await Stage11.buildSegmentedNormalizedGzip(async(start,end)=>signal.slice(start,end),sampleCount,
    {dataProvenance:'segmented acceptance fixture'},
    {channel:0,segmentSeconds,sourceFormat:'synthetic-test',analysisResidual:'direct Float64 signal'});
  assert.ok(result.blob.size>0);
  const text=zlib.gunzipSync(Buffer.from(await result.blob.arrayBuffer())).toString('utf8');
  const data=JSON.parse(text),manifest=data.input_manifest,repro=data.stage11_reproduction;
  const expectedFrames=1+Math.floor((sampleCount-2048)/512);
  assert.equal(data.schema_version,'krm-stage11-normalized-1.1');
  assert.equal(manifest.analysis_profile,'segment-local-median-experimental-v1');
  assert.equal(manifest.resolution_profile,'segment_local_median_experimental');
  assert.equal(manifest.source_sample_count,sampleCount);
  assert.equal(manifest.frame_count,expectedFrames);
  assert.equal(manifest.segment_frames,segmentFrames);
  assert.equal(repro.frames,expectedFrames);
  assert.equal(repro.cells,expectedFrames*1025);
  assert.equal(Object.keys(data.cells).length,repro.sparse_records);
  assert.ok(repro.sparse_records>0);
  assert.equal(Object.values(repro.class_counts).reduce((a,b)=>a+b,0),repro.cells);
  assert.equal(manifest.grid_complete,true);
  assert.equal(manifest.implicit_cell_state,'S0');
  assert.equal(manifest.region_boundary_merging,false);
  for(const [key,record] of Object.entries(data.cells)){
    const [f,b]=key.split(',').map(Number);
    assert.ok(f>=0&&f<expectedFrames&&b>=0&&b<1025);
    assert.ok(['S1','S2','S3'].includes(record.state));
    if(record.state==='S1')assert.ok(Number.isFinite(record.local_floor_power));
    if(record.state==='S2'||record.state==='S3')assert.ok(Number.isFinite(record.delta_db));
  }
  // The experimental profile must not claim canonical whole-recording Stage11 parity.
  assert.equal(repro.parity_with_saved_stage11_summary,false);
  assert.equal(manifest.canonical_kasf_export,false);
  console.log(`PASS Stage11 segmented full-range gzip / ${expectedFrames} frames / ${Object.keys(data.cells).length} sparse cells`);
})().catch(error=>{console.error(error);process.exitCode=1;});
