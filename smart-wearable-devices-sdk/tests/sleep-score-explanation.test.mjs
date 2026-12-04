import fs from 'node:fs';
import vm from 'node:vm';
import assert from 'node:assert/strict';
import ts from 'typescript';
const exports={};
vm.runInNewContext(ts.transpileModule(fs.readFileSync('src/homeDetail/sleepPage/sleepFactors.ts','utf8'),{compilerOptions:{module:ts.ModuleKind.CommonJS}}).outputText,{exports});
const root='../admin_fastapi/tests/fixtures/sleep_score_explanation';
for(const file of fs.readdirSync(root)){
 const response=JSON.parse(fs.readFileSync(root+'/'+file,'utf8'));
 const rows=exports.buildSleepScoreFactors({algorithm:response});
 if(response.scoreExplanation.outcome==='unavailable'){assert.equal(rows.length,0);continue;}
 assert.equal(rows.length,6);
 for(let i=0;i<6;i++){
  const item=response.scoreExplanation.items[i];
  assert.equal(rows[i].value,`${item.score} / ${item.maxScore}分`);
  assert.equal(rows[i].summary,item.key==='hrv'&&item.dataStatus==='default'?'持续记录，了解你的睡眠节奏':item.summary);
  assert.equal(rows[i].dataStatus,item.dataStatus);
 }
 const expected=response.scoreExplanation.items.find(v=>v.key==='efficiency').evidence.percent;
 assert.equal(exports.sleepEfficiencyValue({algorithm:response}),expected);
}
const old=exports.buildSleepScoreFactors({algorithm:{scoreBreakdown:{duration:18.2,efficiency:14}}});
assert.equal(old[0].value,'18.2分');
assert.equal(old[1].value,'暂无分项结果');
console.log('PASS eight handoff responses, API explanations/default statuses, real percentage and legacy fallback');

const breakdown={duration:24.2,deepRem:15,efficiency:20,wake:15,hrv:13,spo2:5};
const explanationItems=Object.entries(breakdown).map(([key,score])=>({key,score,maxScore:key==='duration'?25:20}));
for(const items of [explanationItems,[...explanationItems].reverse(),explanationItems.slice(1),[{key:'duration',score:'24.2'},...explanationItems.slice(1)]]){
 const rows=exports.buildSleepScoreFactors({algorithm:{scoreBreakdown:breakdown,scoreExplanation:{items}}});
 assert.equal(rows.length,6);assert.equal(rows[0].key,'duration');assert.ok(rows[0].value.startsWith('24.2'));
 const sum=rows.reduce((total,row)=>total+Number(row.value.split(' ')[0].replace('分','')),0);
 assert.ok(Math.abs(sum-92.2)<1e-9);
}
console.log('PASS 92.2 total, 24.2 duration first, reordered/absent/malformed explanation item fallback');

const scoreSource=fs.readFileSync('src/homeDetail/sleepPage/components/sleepScore.vue','utf8');
const durationBody=scoreSource.match(/const sleepDurationMinutes = computed\(\(\) => \{([\s\S]*?)\n\}\);/)[1];
const duration=new Function('props','optionalNumber','getSleepStageMinutes',durationBody);
const optional=value=>value==null?null:Number(value);
assert.equal(duration({sleepOverviewObj:{sleepDuration:'400'}},optional,()=>135),400);
assert.equal(duration({sleepOverviewObj:{sleepDuration:'0'}},optional,()=>135),0);
assert.equal(duration({sleepOverviewObj:{}},optional,()=>135),405);
console.log('PASS score card uses canonical main duration rather than supplementary stage sum');

assert.equal(exports.buildSleepScoreFactors({sleepDuration:'320',algorithm:{scoreBreakdown:{duration:13}}})[0].summary,'已记录睡眠 320 分钟');
