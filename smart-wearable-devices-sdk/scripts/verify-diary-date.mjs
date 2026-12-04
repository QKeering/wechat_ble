import assert from 'node:assert/strict';import fs from 'node:fs';import {stripTypeScriptTypes} from 'node:module';
const code=stripTypeScriptTypes(fs.readFileSync('src/appearance/diaryDate.ts','utf8'),{mode:'transform'});const api=await import('data:text/javascript;base64,'+Buffer.from(code).toString('base64'));
for(const value of ['2026-10-22','2026-11-05','2024-02-29'])assert.equal(api.diaryEntryDate(value,'2026-11-05'),value);
for(const value of [null,undefined,'2026-11-06','2026-02-29','2026-04-31','2026-1-01','0000-01-01','invalid'])assert.equal(api.diaryEntryDate(value,'2026-11-05'),'2026-11-05');
const source=fs.readFileSync('src/pagesA/mines/components/V2BodyDiary.vue','utf8'),a=source.indexOf('function pickDate('),b=source.indexOf('\nfunction importLocal',a);assert.ok(a>0&&b>a);
for(const value of ['2026-10-22','2026-11-06','2026-02-29',null]){const date={value:'2026-11-05'},message={value:''};let kept=0,restored=0;const deps={busy:{value:false},pending:{value:null},validDiaryDate:api.validDiaryDate,localDate:()=> '2026-11-05',message,keepDraft:()=>kept++,date,ready:{value:true},restore:()=>restored++};new Function(...Object.keys(deps),stripTypeScriptTypes(source.slice(a,b),{mode:'transform'})+';pickDate({detail:{value:'+JSON.stringify(value)+'}});')(...Object.values(deps));assert.equal(date.value,value==='2026-10-22'?value:'2026-11-05');assert.equal(kept,value==='2026-10-22'?1:0);assert.equal(restored,kept);}
for(const file of ['V13Body.vue','V13SleepRecord.vue'])assert.ok(fs.readFileSync('src/appearance/'+file,'utf8').includes('section=feelings&date=${encodeURIComponent('));
console.log('PASS diary date entry: historical/leap-day retained, invalid/future rejected, picker cannot replace selected date or draft on invalid input; both record routes carry date');

{
 const date={value:'2026-11-05'},ready={value:false};let touched=0;
 const deps={busy:{value:false},pending:{value:null},validDiaryDate:api.validDiaryDate,localDate:()=> '2026-11-05',message:{value:''},keepDraft:()=>touched++,date,ready,restore:()=>touched++};
 new Function(...Object.keys(deps),stripTypeScriptTypes(source.slice(a,b),{mode:'transform'})+";pickDate({detail:{value:'2026-10-22'}});")(...Object.values(deps));
 assert.equal(date.value,'2026-11-05');assert.equal(ready.value,false);assert.equal(touched,0,'Unverified read cannot be bypassed by changing date');
}
{
 const line=fs.readFileSync('src/appearance/V13Activity.vue','utf8').split('\n').find(line=>line.startsWith('const openDiary ='));
 let destination;new Function('uni','props',line+';openDiary();')({navigateTo:({url})=>destination=url},{date:'2026-10-22'});
 assert.equal(destination,'/pagesA/mines/v2Center?section=feelings&date=2026-10-22');
}
console.log('PASS unverified diary date change cannot enable editing; activity entry uses the selected historical day');
