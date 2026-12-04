import assert from 'node:assert/strict';
import {build} from 'esbuild';
await build({entryPoints:['src/appearance/sleepReview.ts'],bundle:true,platform:'node',format:'esm',outfile:'node_modules/.cache/sleep-review-check.mjs'});
const {reviewDates,clock,intervalStyle,validReviewMinutes,reviewSummary}=await import('../node_modules/.cache/sleep-review-check.mjs');
assert.deepEqual(reviewDates('2026-03-02'),['2026-02-24','2026-02-25','2026-02-26','2026-02-27','2026-02-28','2026-03-01','2026-03-02']);
assert.equal(clock('2026-10-25 06:50:00'),'06:50');
const row={date:'2026-10-25',minutes:380,start:'00:30',end:'06:50'};
const style=intervalStyle(row);assert.ok(style);assert.equal(parseFloat(style.width),380/960*100);
assert.equal(intervalStyle({...row,start:'',end:''}),null);
assert.equal(intervalStyle({...row,minutes:null}),null);
assert.equal(intervalStyle({...row,failed:true}),null);
assert.equal(validReviewMinutes(0),null);assert.equal(validReviewMinutes(null),null);assert.equal(validReviewMinutes(1100),null);
assert.equal(validReviewMinutes(380),380);
console.log('Seven-night review calendar, midnight intervals and missing data checks passed.');
await build({entryPoints:['src/appearance/sleepBand.ts'],bundle:true,platform:'node',format:'esm',outfile:'node_modules/.cache/sleep-band-check.mjs'});
const {sleepBand}=await import('../node_modules/.cache/sleep-band-check.mjs');
const points=[{startTime:'23:00',endTime:'01:00',stageCode:3},{startTime:'01:00',endTime:'01:20',stageCode:1},{startTime:'01:40',endTime:'03:00',stageCode:4}];
const band=sleepBand(points,'23:00','03:00');
assert.equal(band.length,3);
assert.equal(band[1].stage,'awake');
assert.equal(band.reduce((sum,item)=>sum+item.minutes,0),220,'A 20-minute missing interval stays missing');
assert.equal(sleepBand([{time:'00:30',stageCode:3}],'00:30','06:50').length,0,'Point-only data must not invent interval endpoints');
assert.equal(sleepBand([{time:'00:30',duration:30,stageCode:0}],'00:30','06:50').length,0,'Unknown stage zero is not awake');
assert.equal(sleepBand(points,'00:00','00:00').length,0);
console.log('V13 sleep band explicit intervals, awake states and gap checks passed.');

assert.deepEqual(reviewDates('2026-02-30'),[]);
assert.deepEqual(reviewDates('2026-02-29'),[]);
assert.equal(reviewDates('2024-02-29').at(-1),'2024-02-29');
assert.equal(clock('2026-11-01 25:60:00'),'');
assert.equal(validReviewMinutes([380]),null);
const summary=reviewSummary([
 {date:'a',minutes:360,start:'',end:''},
 {date:'b',minutes:420,start:'',end:''},
 {date:'c',minutes:null,start:'',end:''},
 {date:'d',minutes:600,start:'',end:'',failed:true},
 {date:'e',minutes:900,start:'',end:'',suspicious:true}
]);
assert.deepEqual(summary,{count:2,minutes:390,failed:1,review:1,missing:1});
assert.equal(reviewSummary([]).minutes,null);
console.log('PASS strict review dates and separate reported/missing/failed/review-required average');

await build({entryPoints:['src/appearance/preferences.ts'],bundle:true,platform:'node',format:'esm',outfile:'node_modules/.cache/appearance-number-check.mjs'});
const {optionalNumber,durationParts,durationText}=await import('../node_modules/.cache/appearance-number-check.mjs');
for(const value of [null,undefined,true,false,[],[380],{}, {valueOf:()=>380},''])assert.equal(optionalNumber(value),null);
assert.equal(optionalNumber(0),0);assert.equal(optionalNumber('380'),380);
for(const [value,hours,minutes] of [[59.7,1,0],[119.6,2,0],[359.7,6,0],[59.49,0,59],[380,6,20]]){
 assert.deepEqual(durationParts(value),{hours,minutes});assert.equal(durationText(value),`${hours}小时${minutes}分`);
}
assert.equal(durationParts(null),null);
console.log('PASS primitive numeric validation and one-time duration rounding across hour boundaries');

assert.equal(reviewDates('2026-03-02',30).length,30);assert.equal(reviewDates('2026-03-02',30)[0],'2026-02-01');assert.equal(reviewDates('2026-03-02',30).at(-1),'2026-03-02');assert.deepEqual(reviewDates('2026-03-02',10),[]);
console.log('PASS 7/30-night windows preserve real calendar days across month boundaries and reject unsupported range');

assert.deepEqual(sleepBand([null,undefined,false,[],...points],'23:00','03:00'),band,'Malformed entries cannot crash or alter valid explicit timeline');

for(const value of ['23:00:99','23:00extra','prefix 23:00',[ '23:00' ],{},null])assert.equal(clock(value),'');
assert.equal(clock('2026-10-25T06:50:30.123+08:00'),'06:50');
console.log('PASS review clock accepts complete time fields, rejects malformed seconds/trailing text/non-string values');

for(const stage of [[1],{toString:()=> 'AWAKE'},true])assert.deepEqual(sleepBand([{stageCode:stage,startTime:'23:00',endTime:'23:10'}],'22:00','07:00'),[]);
assert.deepEqual(sleepBand([{stageCode:'DEEP',startTime:'23:30',endTime:'23:00'}],'22:00','07:00'),[],'An impossible23.5-hour stage must not be clipped into the remainder of the night');
const genuine=sleepBand([{stageCode:'LIGHT',startTime:'23:30',endTime:'00:30'},{stageCode:'AWAKE',startTime:'00:30',endTime:'00:40'}],'22:00','07:00');assert.equal(genuine.length,2);assert.equal(genuine[0].minutes,60);assert.equal(genuine[1].minutes,10);
console.log('PASS actual sleep band rejects coerced stages and impossible pre-clip interval; genuine cross-midnight sleep/awake durations retained');
