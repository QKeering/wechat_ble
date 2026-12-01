import assert from 'node:assert/strict';
import {build,transform} from 'esbuild';
import fs from 'node:fs';
import ts from 'typescript';
await build({entryPoints:['src/pagesA/mines/components/historyCalendar.ts'],bundle:true,platform:'node',format:'esm',outfile:'node_modules/.cache/history-calendar-check.mjs'});
const {validCalendarDate,moveCalendarMonth,calendarCells}=await import('../node_modules/.cache/history-calendar-check.mjs');
assert.equal(validCalendarDate('2024-02-29'),true);
assert.equal(validCalendarDate('2026-02-29'),false);
assert.equal(validCalendarDate('2026-02-30'),false);
assert.equal(moveCalendarMonth('2026-01',-1),'2025-12');
assert.equal(moveCalendarMonth('2026-12',1),'2027-01');
assert.equal(moveCalendarMonth('bad',1),'');
const feb=calendarCells('2024-02');
assert.equal(feb.filter(Boolean).length,29);
assert.equal(feb.indexOf('2024-02-01'),3,'Monday-first calendar aligns Thursday');
assert.equal(feb.length%7,0);
const march=calendarCells('2026-03').filter(Boolean);
assert.equal(march.length,31,'DST boundaries do not omit calendar dates');
assert.equal(march[0],'2026-03-01');assert.equal(march.at(-1),'2026-03-31');
console.log('History calendar leap days, year boundaries, Monday alignment and DST-safe dates passed.');

const source=fs.readFileSync('src/pagesA/mines/historyDate.vue','utf8').split('<script setup lang="ts">')[1].split('</script>')[0];
const ast=ts.createSourceFile('calendar.ts',source,ts.ScriptTarget.Latest,true),node=ast.statements.find(n=>ts.isFunctionDeclaration(n)&&n.name.text==='confirm');const code=(await transform(node.getText(ast),{loader:'ts'})).code;
for(const mode of ['normal','return-failed','no-opener','future','invalid']){
 let emits=0,returns=0,failed;const d={confirming:{value:false},committed:{value:''},selected:{value:mode==='future'?'2099-01-01':mode==='invalid'?'2026-02-30':'2026-11-01'},validCalendarDate,localDate:()=> '2026-11-05',proxy:mode==='no-opener'?{}:{getOpenerEventChannel:()=>({emit:()=>emits++})},message:{value:''},uni:{navigateBack:options=>{returns++;failed=options.fail;}}};
 const confirm=new Function(...Object.keys(d),code+';return confirm;')(...Object.values(d));confirm();confirm();
 if(['normal','return-failed'].includes(mode)){assert.equal(emits,1);assert.equal(returns,1);if(mode==='return-failed'){failed();assert.equal(d.confirming.value,false);confirm();assert.equal(emits,1);assert.equal(returns,2);assert.ok(d.message.value==='');}}else{assert.equal(emits,0);assert.equal(returns,0);}
}
console.log('PASS actual calendar confirm: duplicate tap blocked, invalid/future/no-opener do not emit, return retry does not reapply date');

const gestureFunctions=['move','startMonthGesture','endMonthGesture'].map(name=>{
 const fn=ast.statements.find(n=>ts.isFunctionDeclaration(n)&&n.name?.text===name);
 assert.ok(fn,`Execute production ${name}`);return fn.getText(ast);
}).join('\n');
const gestureCode=(await transform('let gestureStart=null;'+gestureFunctions,{loader:'ts',target:'es2022'})).code;
const month={value:'2026-10'};
const gesture=new Function('month','moveCalendarMonth','localDate','confirming',gestureCode+';return {start:startMonthGesture,end:endMonthGesture};')(month,moveCalendarMonth,()=> '2026-11-05',{value:false});
const point=(x,y)=>({clientX:x,clientY:y});
function swipe(x,y){gesture.start({touches:[point(200,200)]});gesture.end({changedTouches:[point(x,y)]});}
swipe(100,205);assert.equal(month.value,'2026-11','Left swipe advances month');
swipe(100,205);assert.equal(month.value,'2026-11','Future month is blocked');
swipe(300,205);assert.equal(month.value,'2026-10','Right swipe returns to prior month');
swipe(210,350);assert.equal(month.value,'2026-10','Vertical scrolling does not switch month');
swipe(180,200);assert.equal(month.value,'2026-10','Tap jitter does not switch month');
gesture.end({changedTouches:[point(0,200)]});assert.equal(month.value,'2026-10','A finished gesture cannot be replayed');
gesture.start({touches:[point(200,200),point(300,200)]});gesture.end({changedTouches:[point(0,200)]});assert.equal(month.value,'2026-10','Multi-touch does not switch month');
console.log('PASS production calendar swipe: both directions, future boundary, vertical scroll, short touch, replay and multi-touch');

{
 const functions=['selectDate','move','confirm'].map(name=>ast.statements.find(n=>ts.isFunctionDeclaration(n)&&n.name?.text===name).getText(ast)).join('\n');
 const logic=(await transform(functions,{loader:'ts'})).code;
 const selected={value:'2026-10-22'},month={value:'2026-10'},confirming={value:false},message={value:''},committed={value:''};let fail;const emitted=[];
 const deps={selected,month,confirming,message,committed,validCalendarDate,moveCalendarMonth,localDate:()=> '2026-11-05',proxy:{getOpenerEventChannel:()=>({emit:(_,event)=>emitted.push(event.date)})},uni:{navigateBack:o=>fail=o.fail}};
 const handlers=new Function(...Object.keys(deps),logic+';return {selectDate,move,confirm};')(...Object.values(deps));handlers.confirm();handlers.selectDate('2026-10-23');handlers.move(-1);assert.equal(selected.value,'2026-10-22');assert.equal(month.value,'2026-10');assert.deepEqual(emitted,['2026-10-22']);
 fail();handlers.selectDate('2026-10-23');handlers.move(-1);assert.equal(selected.value,'2026-10-23');assert.equal(month.value,'2026-09');handlers.confirm();assert.deepEqual(emitted,['2026-10-22','2026-10-23']);
}
console.log('PASS actual pending calendar return freezes selected date/month; failure releases controls and deliberate new date is emitted once');

{
 const declaration=ast.statements.filter(ts.isVariableStatement).flatMap(n=>[...n.declarationList.declarations]).find(n=>n.name.getText(ast)==='back');const logic=(await transform('const '+declaration.getText(ast)+';',{loader:'ts'})).code;
 for(const pending of [true,false]){let calls=0;new Function('confirming','uni',logic+';back();')({value:pending},{navigateBack:()=>calls++});assert.equal(calls,pending?0:1);}
}
console.log('PASS header/cancel cannot start a second navigation while calendar confirmation is returning');

for(const mode of ['accessor-throw','invalid-emitter','emit-throw','return-throw']){
 let returns=0;const selected={value:'2026-11-01'},confirming={value:false},message={value:''},committed={value:''};
 const proxy={getOpenerEventChannel:()=>{if(mode==='accessor-throw')throw Error();return {emit:mode==='invalid-emitter'?true:()=>{if(mode==='emit-throw')throw Error();}};}};
 const d={selected,confirming,message,committed,proxy,validCalendarDate,localDate:()=> '2026-11-05',uni:{navigateBack:()=>{returns++;throw Error();}}};
 const confirm=new Function(...Object.keys(d),code+';return confirm;')(...Object.values(d));assert.doesNotThrow(confirm);assert.equal(confirming.value,false);assert.equal(selected.value,'2026-11-01');assert.ok(message.value);assert.equal(returns,mode==='return-throw'?1:0);assert.equal(committed.value,mode==='return-throw'?'2026-11-01':'');
}
console.log('PASS actual calendar recovery: throwing opener, invalid emitter, failed emit and throwing navigation preserve selection, release controls and explain retry');
