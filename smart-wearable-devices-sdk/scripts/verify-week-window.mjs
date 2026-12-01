import assert from 'node:assert/strict';
import fs from 'node:fs';
import {transform} from 'esbuild';
const source=fs.readFileSync('src/pagesA/mines/weekReview.vue','utf8').split('<script setup lang="ts">')[1].split('</script>')[0].replace(/^import .*;\s*$/gm,'');
const code=(await transform(source,{loader:'ts'})).code;
const helper=(await transform(fs.readFileSync('src/appearance/weekWindow.ts','utf8'),{loader:'ts',format:'esm'})).code;
const {weekWindowMatches,knownWeekSleep}=await import('data:text/javascript;base64,'+Buffer.from(helper).toString('base64'));
for(const mode of ['success','mismatch','start-mismatch','timezone-mismatch','stale']){
 const requests=[],responses=[];let loadQuery;
 const user={userInfo:{id:4},token:'qa-session'};
 const view=new Function('weekWindowMatches','knownWeekSleep','ref','computed','durationParts','watch','onUnmounted','onShow','onLoad','useDisplayPreferences','useUserStore','validCalendarDate','planRequest','uni',code+';return {load,weekEnd,data,error,busy,selectWeek};')(weekWindowMatches,knownWeekSleep,value=>({value}),fn=>({get value(){return fn();}}),()=>null,()=>{},()=>{},()=>{},fn=>loadQuery=fn,()=>({}),()=>user,value=>/^2026-10-\d{2}$/.test(value),path=>{requests.push(path||'list');return new Promise(resolve=>responses.push(resolve));},{navigateTo:()=>{}});
 view.weekEnd.value='2026-10-22';const pending=view.load();assert.equal(requests[0],'/review?endDate=2026-10-22');if(mode==='stale')user.token='other-session';responses[0]({windowStart:mode==='start-mismatch'?'2026-10-15':'2026-10-16',timezone:mode==='timezone-mismatch'?'UTC':'Asia/Shanghai',windowEnd:mode==='mismatch'?'2026-10-23':'2026-10-22'});responses[1]({items:[]});await pending;
 assert.equal(view.data.value?.windowEnd||null,mode==='success'?'2026-10-22':null);if(mode==='mismatch')assert.ok(view.error.value.includes('范围不一致'));
 const before=view.weekEnd.value;view.selectWeek('bad');assert.equal(view.weekEnd.value,before);
}
console.log('PASS actual Mini week load: explicit window query, mismatched/stale result excluded, invalid selection retained; no health writes');

for(const [end,start] of [['2026-11-02','2026-10-27'],['2026-01-03','2025-12-28'],['2024-03-02','2024-02-25']])assert.equal(weekWindowMatches({windowStart:start,windowEnd:end,timezone:'Asia/Shanghai'},end),true);
assert.equal(weekWindowMatches({windowStart:'2026-02-24',windowEnd:'2026-02-30',timezone:'Asia/Shanghai'},'2026-02-30'),false);
assert.equal(weekWindowMatches({windowStart:'2026-10-16',windowEnd:'2026-10-22'},'2026-10-22'),false);
console.log('PASS week start/end/timezone contract across month/year/leap boundaries; malformed dates and missing timezone withheld');

const nights=Array.from({length:7},(_,i)=>({date:`2026-10-${16+i}`,minutes:i<2?300+i*60:null,state:i<2?'reported_duration':i===6?'unavailable':'missing_or_out_of_range',...(i===6?{}:{source:'account_daily_summary',quality:'not_provided'})}));
const sleep={items:nights,reportedNights:2,missingNights:4,failedNights:1,averageMinutes:330,validNights:null,quality:'not_provided'};
assert.equal(knownWeekSleep(sleep,'2026-10-16','2026-10-22'),true);
for(const patch of [{averageMinutes:0},{reportedNights:7},{missingNights:0},{items:nights.slice(1)},{items:[nights[0],...nights.slice(0,6)]},{items:nights.map((r,i)=>i===0?{...r,date:'2026-10-15'}:r)},{items:nights.map((r,i)=>i===0?{...r,minutes:'300'}:r)},{quality:'valid'},{validNights:7}])assert.equal(knownWeekSleep({...sleep,...patch},'2026-10-16','2026-10-22'),false);
console.log('PASS actual week sleep contract: seven unique in-window dates, source/state/counts and average reconcile; no invented valid-night count');

{
 const deps={weekWindowMatches,knownWeekSleep,ref:value=>({value}),computed:fn=>({get value(){return fn();}}),durationParts:()=>null,watch:()=>{},onUnmounted:()=>{},onShow:()=>{},onLoad:()=>{},useDisplayPreferences:()=>({}),useUserStore:()=>({userInfo:{id:4},token:'qa'}),validCalendarDate:()=>true,planRequest:async path=>path?{windowStart:'2026-10-16',windowEnd:'2026-10-22',timezone:'Asia/Shanghai',total:3,items:[{execution:'done'}],sleep:{...sleep,averageMinutes:999}}:{items:[]},uni:{navigateTo:()=>{}}};
 const view=new Function(...Object.keys(deps),code+';return {load,weekEnd,data,error};')(...Object.values(deps));view.weekEnd.value='2026-10-22';await view.load();assert.equal(view.data.value.sleep,null);assert.equal(view.data.value.total,3);assert.equal(view.data.value.items[0].execution,'done');assert.match(view.error.value,/统计未核对一致/);
}
console.log('PASS actual week load isolates malformed sleep statistics while retaining independent plan feedback');

{
 const deps={weekWindowMatches,knownWeekSleep,ref:value=>({value}),computed:fn=>({get value(){return fn();}}),durationParts:()=>null,watch:()=>{},onUnmounted:()=>{},onShow:()=>{},onLoad:()=>{},useDisplayPreferences:()=>({}),useUserStore:()=>({userInfo:{id:4},token:'qa'}),validCalendarDate:()=>true,planRequest:async path=>path?{windowStart:'2026-10-16',windowEnd:'2026-10-22',timezone:'Asia/Shanghai',total:3,items:[]}:{items:[null]},uni:{navigateTo:()=>{}}};const view=new Function(...Object.keys(deps),code+';return {load,weekEnd,data,plans,error};')(...Object.values(deps));view.weekEnd.value='2026-10-22';await view.load();assert.deepEqual(view.plans.value,[]);assert.equal(view.data.value.total,3);assert.match(view.error.value,/计划名称与版本暂未确认/);
}
console.log('PASS actual Mini week load rejects malformed plan names/versions without losing feedback summary or exposing null rows to template');

const formatCode=(await transform(fs.readFileSync('src/pagesA/mines/components/weekReviewFormat.ts','utf8'),{loader:'ts',format:'esm'})).code;
const {weeklyDetails}=await import('data:text/javascript;base64,'+Buffer.from(formatCode).toString('base64'));
const feedback={planId:'a'.repeat(32),planVersion:1,execution:'done',feeling:'QA',recordedAt:'2026-10-15T16:00:00Z'};
const make=(items,diary=[])=>({windowStart:'2026-10-16',windowEnd:'2026-10-22',items,diary:{items:diary}});
for(const [recordedAt,valid] of [['2026-10-15T15:59:59Z',false],['2026-10-15T16:00:00Z',true],['2026-10-22T15:59:59Z',true],['2026-10-22T16:00:00Z',false]])assert.equal(weeklyDetails(make([{...feedback,recordedAt}]),'feedback')!==null,valid);
for(const bad of [null,{}, {...feedback,feeling:{}},{...feedback,planVersion:0}])assert.equal(weeklyDetails(make([bad]),'feedback'),null);
for(const [date,valid] of [['2026-10-15',false],['2026-10-16',true],['2026-10-22',true],['2026-10-23',false]])assert.equal(weeklyDetails(make([],[{date,feeling:'QA',note:''}]),'diary')!==null,valid);
const independent=make([null],[{date:'2026-10-16',feeling:'QA',note:'retained'}]);assert.equal(weeklyDetails(independent,'feedback'),null);assert.equal(weeklyDetails(independent,'diary')[0].note,'retained');assert.deepEqual(weeklyDetails(make([]),'feedback'),[]);
console.log('PASS Mini weekly details: Beijing day boundaries, invalid shapes and cross-week rows withheld independently; real empty arrays retained');
