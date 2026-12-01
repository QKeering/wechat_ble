import assert from 'node:assert/strict';
import fs from 'node:fs';
import ts from 'typescript';
import {transform} from 'esbuild';
import {computed,ref} from 'vue';
const module={exports:{}};new Function('module','exports',(await transform(fs.readFileSync('src/appearance/preferences.ts','utf8'),{loader:'ts',format:'cjs'})).code)(module,module.exports);
const {dailySleepMinutes,invalidDailySleepMinutes,optionalNumber}=module.exports;
async function actual(path,names,deps){const s=fs.readFileSync(path,'utf8').split('<script setup lang="ts">')[1].split('</script>')[0],ast=ts.createSourceFile('view.ts',s,ts.ScriptTarget.Latest,true);const rows=ast.statements.filter(ts.isVariableStatement).flatMap(n=>[...n.declarationList.declarations]).filter(n=>names.includes(n.name.getText(ast)));const code=(await transform(rows.map(n=>'const '+n.getText(ast)+';').join('\n'),{loader:'ts'})).code;return new Function(...Object.keys(deps),code+';return {'+names.join(',')+'};')(...Object.values(deps));}
for(const value of [null,'',0,342,'342',1440,1441,-1,Infinity,NaN]){
 const valid=[342,'342',1440].includes(value);
 const body=await actual('src/appearance/V13Body.vue',['sleepNeedsReview','sleepMinutes','activitySteps','activityMinutes','noRecords'],{loading:ref(false),error:ref(''),failed:ref({}),measurements:ref([]),activity:ref({}),optionalNumber,computed,sleep:ref({sleepDuration:value}),ring:{},dailySleepMinutes,invalidDailySleepMinutes,isSuspiciousRwSleepRecord:()=>false,resolveRingProtocol:()=>''});
 const record=await actual('src/appearance/V13SleepRecord.vue',['recordNeedsReview','minutes'],{computed,props:{detail:{sleepDuration:value}},dailySleepMinutes,invalidDailySleepMinutes});
 assert.equal(body.sleepMinutes.value,valid?Number(value):null);assert.equal(record.minutes.value,body.sleepMinutes.value);assert.equal(record.recordNeedsReview.value,body.sleepNeedsReview.value);assert.equal(body.noRecords.value,!valid&&!body.sleepNeedsReview.value);
}
console.log('PASS actual Body and SleepRecord computed: shared valid daily duration, zero/missing remain absent, overday/negative/nonfinite records withheld consistently');

const scoreModule={exports:{}};new Function('module','exports',(await transform(fs.readFileSync('src/utils/sleepOverview.ts','utf8'),{loader:'ts',format:'cjs'})).code)(scoreModule,scoreModule.exports);
const {normalizeSleepScore}=scoreModule.exports;
for(const [input,expected] of [[0,0],['0分',0],[82,82],[' 82 分 ',82],[82.6,83],[100,100],[null,null],[false,null],[[82],null],[{},null],['bad82',null],['82/100',null],['-1',null],[101,null],['',null]])assert.equal(normalizeSleepScore(input),expected);
for(const [duration,score,expected] of [[380,0,0],[380,'0分',0],[0,0,null],[null,0,null],[380,'bad82',null],[380,82,82]]){
 const view=await actual('src/homeDetail/sleepPage/components/sleepScore.vue',['sleepScoreValue','sleepQualityText'],{computed,dailySleepMinutes,normalizeSleepScore,props:{sleepOverviewObj:{sleepDuration:duration,sleepScore:score}}});assert.equal(view.sleepScoreValue.value,expected);assert.equal(view.sleepQualityText.value,expected==null?'--':expected===0?'较差':'优秀');
}
console.log('PASS shared score parser and actual detail computed preserve genuine zero with valid sleep, withhold empty-night score and reject malformed score text/types');
for(const [step,motionTime,expectedStep,expectedMinutes] of [[0,0,0,0],[123,20,123,20],['123','20',123,20],[1.5,1441,null,null],[-1,-1,null,null],[null,null,null,null],[Infinity,Infinity,null,null],[true,[],null,null]]){
 const result=await actual('src/appearance/V13Body.vue',['activitySteps','activityMinutes'],{activity:ref({step,motionTime}),optionalNumber,computed});
 assert.equal(result.activitySteps.value,expectedStep);assert.equal(result.activityMinutes.value,expectedMinutes);
}
console.log('PASS actual Body activity: safe whole steps and daily minutes only; true zero retained, malformed/overday values withheld consistently with activity detail');
