import assert from 'node:assert/strict';
import fs from 'node:fs';
import {transform} from 'esbuild';
const code=(await transform(fs.readFileSync('src/pagesA/mines/components/weekReviewFormat.ts','utf8').replaceAll('export function','function'),{loader:'ts'})).code;
const {durationParts,duration,count,execution,rows,knownFeedbackCounts}=new Function(code+';return {durationParts,duration,count,execution,rows,knownFeedbackCounts};')();
for(const value of ['',false,true,[],{},null,undefined,NaN,Infinity,-1,1441]){assert.equal(durationParts(value),null);assert.equal(duration(value),'暂无可计算时长');}
assert.deepEqual(durationParts(59.6),{hours:1,minutes:0});assert.equal(duration(0),'0小时0分');assert.equal(count(0),'0');for(const n of [false,'',null,-1,1.2])assert.equal(count(n),'待核对');assert.equal(execution('skip'),'暂不反馈');assert.equal(execution('missing'),'执行状态待核对');assert.deepEqual(rows(null),[]);assert.deepEqual(rows([null,[],1,{date:'qa'}]),[{date:'qa'}]);
console.log('PASS actual Mini week formatting: invalid values not coerced to zero, numeric zero retained, minute carry correct, unknown counts/execution distinct, malformed rows filtered');

const summary={source:'user_reported_feedback',timezone:'Asia/Shanghai',truncated:false,total:0,counts:{done:0,not_done:0,skipped:0,skip:0}};assert.equal(knownFeedbackCounts(summary),true);assert.equal(knownFeedbackCounts({...summary,total:3,counts:{done:1,not_done:1,skipped:0,skip:1}}),true);for(const patch of [{source:'device'},{timezone:'UTC'},{truncated:undefined},{total:1},{counts:{done:0}},{total:-1},{counts:{...summary.counts,done:Infinity}},{total:'0'}])assert.equal(knownFeedbackCounts({...summary,...patch}),false);
console.log('PASS feedback aggregate contract: confirmed zero retained, total equals all four classes, unknown source/timezone/truncation/counts stay unconfirmed');
