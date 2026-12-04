import assert from 'node:assert/strict';
import fs from 'node:fs';
import ts from 'typescript';
import {transform} from 'esbuild';
const source=fs.readFileSync('src/appearance/V13Body.vue','utf8').split('<script setup lang="ts">')[1].split('</script>')[0];
const ast=ts.createSourceFile('body.ts',source,ts.ScriptTarget.Latest,true);
const module={exports:{}};new Function('module','exports',(await transform(fs.readFileSync('src/appearance/diaryDate.ts','utf8'),{loader:'ts',format:'cjs'})).code)(module,module.exports);
const {validDiaryDate}=module.exports;
async function actual(name,d){d={props:{},entryDateApplied:false,...d};let n=ast.statements.find(n=>ts.isFunctionDeclaration(n)&&n.name.text===name);if(!n){const dec=ast.statements.filter(ts.isVariableStatement).flatMap(n=>[...n.declarationList.declarations]).find(n=>n.name.getText(ast)===name);n={getText:()=>`const ${dec.getText(ast)};`};}return new Function(...Object.keys(d),(await transform(n.getText(ast),{loader:'ts'})).code+';return '+name)(...Object.values(d));}
for(const value of ['2026-10-22','2024-02-29','2026-11-06','2026-02-30','2026-13-01','invalid','']){
 const valid=validDiaryDate(value,'2026-11-05');let removed=0,opened=0,loads=0;const date={value:'2026-11-05'};
 const deps={date,localDate:()=> '2026-11-05',validDiaryDate,showTrends:()=>opened++,load:()=>loads++,uni:{getStorageSync:()=>value,removeStorageSync:()=>removed++}};
 (await actual('consumeReviewRequest',deps))();assert.equal(date.value,valid?value:'2026-11-05');assert.equal(opened,valid?1:0);assert.equal(removed,value?1:0);
 date.value='2026-11-05';(await actual('selectRecordDate',deps))(value);assert.equal(date.value,valid?value:'2026-11-05');assert.equal(loads,valid?1:0);
 let route;deps.uni.navigateTo=options=>route=options.url;(await actual('detail',deps))('/homeDetail/sleepPage/sleepPage',value);assert.equal(route,valid?`/homeDetail/sleepPage/sleepPage?selectedDate=${value}&selectedDayIndex=3`:undefined);
}
{
 let channel;let loads=0;const date={value:'2026-11-05'};
 const deps={date,localDate:()=> '2026-11-05',validDiaryDate,load:()=>loads++,uni:{navigateTo:options=>channel=options.events.selectedDate}};
 deps.selectRecordDate=await actual('selectRecordDate',deps);
 (await actual('openCalendar',deps))();channel({date:'2026-10-22'});assert.equal(date.value,'2026-10-22');assert.equal(loads,1);channel({date:'2026-02-30'});assert.equal(date.value,'2026-10-22');assert.equal(loads,1);
}
console.log('PASS actual Body date entries: calendar event, trend handoff and detail carry the same valid nonfuture date; malformed/future dates never replace context or fetch; invalid handoff consumed once');

for(const value of ['2026-10-22','2026-02-30','2026-11-06','']){const date={value:'2026-11-05'},mode={value:'trends'},removed=[];const d={date,mode,localDate:()=> '2026-11-05',validDiaryDate,uni:{getStorageSync:()=>value,removeStorageSync:key=>removed.push(key)}};const valid=validDiaryDate(value,'2026-11-05');assert.equal((await actual('consumeBodyDate',d))(),valid);assert.equal(date.value,valid?value:'2026-11-05');assert.equal(mode.value,valid?'records':'trends');if(value)assert.ok(removed.includes('qkeer:v2-body-date'));if(valid)assert.ok(removed.includes('qkeer:v13-review-date'));}
console.log('PASS no-record return consumes valid selected date once, restores record mode and cannot replay an old trend date');

for(const failure of ['read','qkeer:v2-body-date','qkeer:v13-review-date']){
 const date={value:'2026-11-05'},mode={value:'trends'},handoffError={value:''};let failing=true,reviews=0;
 const deps={date,mode,handoffError,validDiaryDate,localDate:()=> '2026-11-05',uni:{getStorageSync:()=>{if(failing&&failure==='read')throw Error('storage');return '2026-10-22';},removeStorageSync:key=>{if(failing&&failure===key)throw Error('storage');}}};
 deps.consumeBodyDate=await actual('consumeBodyDate',deps);deps.consumeReviewRequest=()=>reviews++;
 const consume=await actual('consumePendingDate',deps);consume();assert.match(handoffError.value,/日期未能恢复/);assert.equal(date.value,'2026-11-05');assert.equal(mode.value,'trends');assert.equal(reviews,0);
 failing=false;consume();assert.equal(handoffError.value,'');assert.equal(date.value,'2026-10-22');assert.equal(mode.value,'records');assert.equal(reviews,0);
}
assert.match(source,/onShow\(consumePendingDate\)/);assert.match(fs.readFileSync('src/appearance/V13Body.vue','utf8'),/@tap="consumePendingDate"/);
console.log('PASS actual date handoff storage failures: preserve current context, suppress unrelated trend fallback, expose retry and recover original selected date');

{
 const date={value:'2026-11-05'},mode={value:'trends'},handoffError={value:''};const d={props:{initialDate:'2026-10-22'},date,mode,handoffError,localDate:()=> '2026-11-05',validDiaryDate,consumeBodyDate:()=>{throw Error('must not consume global date cache');},consumeReviewRequest:()=>{throw Error('must not consume trend cache');}};
 const consume=await actual('consumePendingDate',d);consume();assert.equal(date.value,'2026-10-22');assert.equal(mode.value,'records');date.value='2026-10-23';consume();assert.equal(date.value,'2026-10-23');assert.equal(handoffError.value,'');
}
console.log('PASS stacked feedback records initializes explicit date once, preserves calendar choice on return, never consumes global date keys');
