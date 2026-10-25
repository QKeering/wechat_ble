import fs from 'node:fs';
import vm from 'node:vm';
import assert from 'node:assert/strict';
import ts from 'typescript';
const js = ts.transpileModule(fs.readFileSync('src/utils/l19PpgRate.ts', 'utf8'), { compilerOptions: { module: ts.ModuleKind.CommonJS } }).outputText;
const sandbox = { exports: {} }; vm.runInNewContext(js, sandbox);
const infer = sandbox.exports.inferL19PpgRate;
const packets = (hz, seconds=120) => Array.from({ length: Math.floor(hz*seconds/8) }, (_, i) => ({ at: (i+1)*8000/hz, total: (i+1)*8 }));
for (const hz of [25,50,100]) {
 const list = packets(hz); assert.equal(infer(list,list.at(-1).total,120),hz);
}
const short = packets(25,82); assert.equal(infer(short,short.at(-1).total,120),null);
const burst = packets(25).map((p,i)=>({...p,at:Math.floor(i/10)*3200})); assert.equal(infer(burst,3000,120),null);
const gap = packets(25).map((p,i)=>({...p,at:p.at+(i>180?2000:0)})); assert.equal(infer(gap,3000,120),null);
assert.equal(infer(packets(100),12000,120),100);
const half = packets(25).map((p,i)=>({...p,at:p.at*(i>180?1:0.5)})); assert.equal(infer(half,3000,120),null);
const page = fs.readFileSync('src/pagesA/mines/ppgCollection.vue','utf8'); assert.ok(!page.includes('<picker')); assert.ok(page.includes('sample_rate_hz: sourceRate,'));
console.log('L19 auto-rate: 25/50 Hz, truncated, burst, gap, unsupported and changing-rate cases passed.');

const partial = sandbox.exports.inferL19PartialCapture;
for (const hz of [25,50,100]) {
 for (const seconds of [15,16,30,60,82,118,120]) {
  const list=packets(hz,seconds), count=list.at(-1).total;
  const result=partial(list,count);
  if(count/hz <15) {assert.equal(result,null);continue;}
  assert.equal(result.rate,hz);assert.equal(result.duration,count/hz);
 }
 const list=packets(hz,10);assert.equal(partial(list,list.at(-1).total),null);
}
assert.equal(partial(burst,3000),null);
assert.equal(partial(gap,3000),null);
console.log('Partial capture: stable15–120s accepted at actual duration; short, gaps and burst delivery rejected.');

const extra = packets(50,122);const bounded = partial(extra,extra.at(-1).total);
assert.equal(bounded.rate,50);assert.equal(bounded.duration,120);assert.equal(bounded.sampleCount,6000);
const boundary = packets(50,122).map(p=>({...p,at:p.at*120/122}));
assert.equal(partial(boundary,6100).sampleCount,6000);
console.log('6100-point boundary capture accepted and trimmed to6000 actual samples; no padding.');

for(const hz of [25,50,100]) {
 const count=hz*15;const arrivals=[];
 for(let n=8;n<count;n+=8) arrivals.push({at:n/hz*1000,total:n});
 arrivals.push({at:15000,total:count});
 assert.equal(partial(arrivals,count).rate,hz);
 assert.equal(partial(arrivals,count).duration,15);
}
console.log('Exact15s windows accepted without padding at25 and50Hz.');

const select = sandbox.exports.selectL19Capture;
const base=packets(25).map(p=>({...p,count:8}));
const withPause=base.map((p,i)=>({...p,at:p.at+(i>=150?6000:0),breakBefore:i===150}));
const selected=select(withPause); assert.ok(selected);assert.ok(selected.duration>=15); assert.equal(selected.rate,25);
assert.ok(selected.offset>=1200 || selected.offset+selected.sampleCount<=1200);
const tooShort=packets(25,10).map(p=>({...p,count:8})); assert.equal(select(tooShort),null);
assert.equal(select(base).sampleCount,3000);
console.log('Stable-segment selection: pause does not reject other valid data; selected slices never span a gap.');

const screenshot = Array.from({length:1196},(_,i)=>({at:i*119100/1195,total:(i+1)*10,count:10}));
const found=select(screenshot);
assert.equal(found.rate,100);assert.equal(found.sampleCount,11960);assert.equal(found.duration,119.6);
console.log('11960 points /1196 packets /119.1s recognized as100Hz and accepted at119.6s sample-window duration.');

const packetCountStep = screenshot.map((p,i)=>({...p,sequence:(i*10)%256,breakBefore:i>0}));
const diagnostic=sandbox.exports.summarizeL19Transport(packetCountStep);
assert.equal(diagnostic.sequenceSteps[10],1195);assert.equal(diagnostic.sequenceCuts,1195);
assert.equal(diagnostic.longestSegmentSeconds,0);
console.log('Transport diagnostics identify sequence-step10 splitting every packet; no waveform included.');

const batched=screenshot.map(p=>({...p}));
for(let n=1;n<=35;n++) { const i=n*32;batched[i].at=batched[i-1].at; }
const before=sandbox.exports.summarizeL19Transport(batched);
assert.equal(before.sameTimestamp,35);assert.equal(before.sequenceCuts,0);assert.equal(before.longGaps,0);
const batchCapture=select(batched);
assert.equal(batchCapture.rate,100);assert.equal(batchCapture.sampleCount,11960);
assert.equal(batchCapture.duration,119.6);
const groups=sandbox.exports.coalesceL19Arrivals(batched);
assert.equal(groups.length,1196-35);
assert.equal(groups.reduce((sum,p)=>sum+p.count,0),11960);
const sameTimeGap=[{at:100,total:10,count:10},{at:100,total:20,count:10,breakBefore:true}];
assert.equal(sandbox.exports.coalesceL19Arrivals(sameTimeGap).length,2);
assert.equal(select(burst.map(p=>({...p,count:8}))),null);
console.log('Real-device pattern:35 same-ms callbacks preserved11960 samples and accepted100Hz; real gaps remain rejected.');
