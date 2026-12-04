import assert from 'node:assert/strict';
import fs from 'node:fs';
import {transform} from 'esbuild';
const source=fs.readFileSync('src/pagesA/mines/metricDefinitions.vue','utf8').split('<script setup lang="ts">')[1].split('</script>')[0].replace(/^import .*;\s*$/gm,'');
const code=(await transform(source,{loader:'ts'})).code;
for(const query of [{date:'2026-11-01',metric:'sleep'},{selectedDate:'2026-11-02',metric:'hrv'},{date:'bad',metric:'unknown'}]){
 let load,ready,ticks=0;const scroll=[],backs=[];
 const view=new Function('ref','onLoad','onReady','useDisplayPreferences','validDiaryDate','localDate','nextTick','uni',code+';return {date,focus,expanded,toggle,jump,back};')(value=>({value}),fn=>load=fn,fn=>ready=fn,()=>({}),day=>/^2026-11-0[12]$/.test(day),()=> '2026-11-06',async()=>{ticks++;},{pageScrollTo:options=>scroll.push(options),navigateBack:()=>backs.push(true)});
 load(query);assert.equal(view.date.value,query.date==='bad'?'':query.date||query.selectedDate);assert.equal(view.focus.value,query.metric==='hrv'?'hrv':'sleep');assert.deepEqual(view.expanded.value,[view.focus.value]);
 view.toggle(view.focus.value);assert.deepEqual(view.expanded.value,[]);await view.jump('heart');assert.ok(view.expanded.value.includes('heart'));assert.equal(ticks,1);assert.equal(scroll.at(-1).selector,'#definition-heart');view.back();assert.equal(backs.length,1);
}
console.log('PASS actual Mini definition page: date/selectedDate kept, invalid date ignored, source focus opens, disclosure toggles, jump waits for layout, back uses original stack');

for(const mode of ['fallback','save-failed','tab-failed','future']){
 let load;const writes=[],tabs=[];const d={ref:value=>({value}),onLoad:fn=>load=fn,onReady:()=>{},useDisplayPreferences:()=>({}),validDiaryDate:(day,today)=>/^2026-11-\d{2}$/.test(day)&&day<=today,localDate:()=> '2026-11-06',nextTick:async()=>{},uni:{navigateBack:o=>o.fail(),setStorageSync:(key,value)=>{if(mode==='save-failed')throw Error('storage');writes.push([key,value]);},switchTab:o=>{tabs.push(o.url);if(mode==='tab-failed')o.fail();}}};
 const page=new Function(...Object.keys(d),code+';return {date,message,back};')(...Object.values(d));load({date:mode==='future'?'2026-11-07':'2026-11-02',metric:'heart'});page.back();
 assert.deepEqual(writes,mode==='save-failed'||mode==='future'?[]:[['qkeer:v2-body-date','2026-11-02']]);assert.deepEqual(tabs,mode==='save-failed'?[]:['/pages/health/health']);assert.equal(!!page.message.value,['save-failed','tab-failed'].includes(mode));if(mode==='future')assert.equal(page.date.value,'');
}
assert.match(fs.readFileSync('src/pagesA/mines/metricDefinitions.vue','utf8'),/<V13Header[^>]*:back-action="back"/);
console.log('PASS definition return fallback preserves valid original date, future date ignored, failed handoff stays retryable');
