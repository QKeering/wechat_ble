import assert from 'node:assert/strict';import fs from 'node:fs';import vm from 'node:vm';import ts from 'typescript';
const exports={};vm.runInNewContext(ts.transpileModule(fs.readFileSync('src/homeDetail/exercise/activityTrend.ts','utf8'),{compilerOptions:{module:ts.ModuleKind.CommonJS,target:ts.ScriptTarget.ES2020}}).outputText,{exports});
const cumulative=exports.activityTrend([{time:'00:00',value:0},{time:'00:05',value:0},{time:'00:25',value:0},{time:'00:30',value:10},{time:'00:45',value:20},{time:'01:00',value:30}],'cumulative');
assert.equal(cumulative[0][1],0);assert.equal(cumulative.at(-1)[1],30);assert.equal(cumulative[1][1],0);
assert.equal(exports.activityTrend([{time:'静息',value:90},{time:'低强度',value:5}],'intensity').length,0);
const intensity=exports.activityTrend([{time:'10:00',value:0},{time:'10:05',value:100}],'intensity');assert.equal(intensity[0][1],50);
assert.ok(exports.activityTrend([{time:'10:00',value:100},{time:'10:05',value:0}],'cumulative').some(p=>p[1]===null));
assert.ok(exports.activityTrend([{time:'10:00',value:5},{time:'12:00',value:20}],'cumulative').some(p=>p[1]===null));
console.log('PASS endpoints, quiet periods, category rejection, sample mean, reset and gaps');

const intervals=exports.intervalCalorieTrend([{time:'00:00',value:0},{time:'00:30',value:10},{time:'01:00',value:40}],960,1440);
assert.deepEqual(JSON.parse(JSON.stringify(intervals)),[[15,30],[45,50]]);
assert.equal(intervals.reduce((sum,p)=>sum+p[1],0),80);
assert.equal(exports.intervalCalorieTrend([{time:'00:00',value:20},{time:'00:30',value:0}],960)[0][1],20);
assert.ok(exports.intervalCalorieTrend([{time:'00:00',value:0},{time:'02:00',value:40}],960).every(p=>p[1]===20));
assert.equal(exports.intervalCalorieTrend([{time:'00:00',value:0},{time:'00:30',value:10},{time:'01:00',value:40}],960,45).length,1);
console.log('PASS half-hour differences, basal per interval, energy sum, reset/gap exclusion and elapsed cutoff');

assert.equal(exports.intervalCalorieTrend([{time:'00:05',value:0},{time:'00:30',value:10}],960)[0][1],30);
console.log('PASS partial coverage retains actual increments, gaps/resets retain basal estimate only');
assert.equal(exports.activityTrend([{time:'17:45',value:53},{time:'17:50',value:47},{time:'17:55',value:56}],'intensity',255)[0][1],52);
assert.equal(exports.activityTrend([{time:'17:45',value:132}],'intensity',255)[0][1],132);
console.log('PASS native raw activity 47/53/56 preserved and averaged without grade clamping');
