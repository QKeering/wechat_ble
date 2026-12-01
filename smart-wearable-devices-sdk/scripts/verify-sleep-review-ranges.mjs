import assert from 'node:assert/strict';
import fs from 'node:fs';
import {transform,build} from 'esbuild';
import ts from 'typescript';
const helpersBuild=await build({entryPoints:['src/appearance/sleepReview.ts'],bundle:true,platform:'node',format:'esm',write:false});
const {reviewDates,validReviewMinutes}=await import('data:text/javascript;base64,'+Buffer.from(helpersBuild.outputFiles[0].text).toString('base64'));
const source=fs.readFileSync('src/appearance/useSleepReview.ts','utf8').replace(/^import .*;\s*$/gm,'').replace('export const useSleepReview','const useSleepReview');
const code=(await transform(source,{loader:'ts'})).code;
for(const count of [7,30]){
 let overviews=0,segments=0,active=0,max=0;
 const d={ref:value=>({value}),watch:()=>{},getCurrentScope:()=>false,onScopeDispose:()=>{},useUserStore:()=>({userInfo:{id:4},token:'qa-session'}),useRingStore:()=>({}),resolveRingProtocol:()=> 'legacy',isSuspiciousRwSleepRecord:()=>false,reviewDates,validReviewMinutes,getSleepOverview:async()=>{overviews++;active++;max=Math.max(max,active);await Promise.resolve();active--;return {data:{sleepDuration:360,awakeCount:1}};},getSleepSegment:async()=>{segments++;return {data:{startTime:'23:00',endTime:'05:00'}};}};
 const use=new Function(...Object.keys(d),code+';return useSleepReview;')(...Object.values(d));const state=use(()=> '2026-03-02',()=>count);const flight=state.load();assert.equal(state.load(),flight);await flight;
 assert.equal(overviews,count);assert.equal(segments,count===7?7:0);assert.equal(state.rows.value.length,count);assert.equal(state.rows.value.at(-1).date,'2026-03-02');assert.equal(state.rows.value[0].minutes,360);assert.ok(max<=2);assert.equal(state.loading.value,false);
}
console.log('PASS actual 7/30-night loader: keyed/coalesced range, bounded two overview calls, full window preserved, 30-night no redundant interval calls');

{
 let count=7,calls=0,changed;const old=[];const d={ref:value=>({value}),watch:(sources,fn)=>changed=fn,getCurrentScope:()=>false,onScopeDispose:()=>{},useUserStore:()=>({userInfo:{id:4},token:'qa'}),useRingStore:()=>({}),resolveRingProtocol:()=> 'legacy',isSuspiciousRwSleepRecord:()=>false,reviewDates,validReviewMinutes,getSleepOverview:()=>{calls++;return calls<=2?new Promise(resolve=>old.push(resolve)):Promise.resolve({data:{sleepDuration:360}});},getSleepSegment:async()=>({data:{}})};
 const use=new Function(...Object.keys(d),code+';return useSleepReview;')(...Object.values(d));const state=use(()=> '2026-03-02',()=>count);const first=state.load();count=30;changed();await state.load();assert.equal(state.rows.value.length,30);for(const resolve of old)resolve({data:{sleepDuration:900}});await first;assert.equal(state.rows.value.length,30);assert.ok(state.rows.value.every(row=>row.minutes===360));
}
console.log('PASS actual range change: delayed seven-night response cannot overwrite completed thirty-night data');

{
 const view=fs.readFileSync('src/appearance/V13SleepReview.vue','utf8').split('<script setup lang="ts">')[1].split('</script>')[0],ast=ts.createSourceFile('view.ts',view,ts.ScriptTarget.Latest,true),node=ast.statements.filter(ts.isVariableStatement).flatMap(s=>[...s.declarationList.declarations]).find(n=>n.name.getText(ast)==='selectRange');const actual=(await transform('const selectRange='+node.initializer.getText(ast),{loader:'ts'})).code;
 for(const [selected,range,expected] of [['2026-02-05',7,'2026-03-02'],['2026-02-28',7,'2026-02-28'],['2026-02-05',30,'2026-02-05'],['2026-02-28',10,'2026-02-28']]){const days={value:30},selectedDate={value:selected};new Function('days','selectedDate','props','reviewDates',actual+';return selectRange;')(days,selectedDate,{date:'2026-03-02'},reviewDates)(range);assert.equal(selectedDate.value,expected);assert.equal(days.value,range===10?30:range);}
}
console.log('PASS actual range selection: dates still in window retained, out-of-window selection moves to end, invalid range leaves selection untouched');

for(const [payload,failed] of [[null,true],[[],true],[false,true],[{data:null},true],[{data:[]},true],[{code:500,data:{}},true],[{},false],[{data:{sleepDuration:'0'}},false]]){
 const d={ref:value=>({value}),watch:()=>{},getCurrentScope:()=>false,onScopeDispose:()=>{},useUserStore:()=>({userInfo:{id:4},token:'qa'}),useRingStore:()=>({}),resolveRingProtocol:()=> 'legacy',isSuspiciousRwSleepRecord:()=>false,reviewDates,validReviewMinutes,getSleepOverview:async()=>payload,getSleepSegment:async()=>({})};
 const use=new Function(...Object.keys(d),code+';return useSleepReview;')(...Object.values(d));const state=use(()=> '2026-03-02');await state.load();assert.equal(state.rows.value.length,7);assert.ok(state.rows.value.every(row=>row.failed===failed));assert.equal(!!state.error.value,failed);assert.equal(state.loading.value,false);
}
console.log('PASS fulfilled malformed/error payloads become read failures; explicit empty/zero-duration responses remain missing nights');

{
 const d={ref:value=>({value}),watch:()=>{},getCurrentScope:()=>false,onScopeDispose:()=>{},useUserStore:()=>({userInfo:{id:4},token:'qa'}),useRingStore:()=>({}),resolveRingProtocol:()=> 'legacy',isSuspiciousRwSleepRecord:()=>false,reviewDates,validReviewMinutes,getSleepOverview:async()=>({sleepDuration:360}),getSleepSegment:async()=>({data:[]})};
 const use=new Function(...Object.keys(d),code+';return useSleepReview;')(...Object.values(d));const state=use(()=> '2026-03-02');await state.load();assert.ok(state.rows.value.every(row=>!row.failed&&row.intervalFailed&&row.minutes===360&&row.start===''&&row.end===''));assert.ok(state.error.value);
}
console.log('PASS malformed interval preserves independently valid duration and exposes interval retry');
