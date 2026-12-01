import assert from 'node:assert/strict';
import {build} from 'esbuild';
await build({entryPoints:['src/appearance/feelingRecord.ts'],bundle:true,platform:'node',format:'esm',outfile:'node_modules/.cache/feeling-record-check.mjs'});
const {readFeelingRecords,saveFeelingRecord,feelingStorageKey}=await import('../node_modules/.cache/feeling-record-check.mjs');
const legacy={date:'2026-11-01',feeling:'还好',nextStep:'原有安排',version:1,updatedAt:'2026-11-01T00:00:00Z'};
assert.equal(readFeelingRecords([legacy]).length,1,'Existing records without a note stay readable');
let items=saveFeelingRecord([legacy],legacy.date,'有些累',legacy.nextStep,' 自己补充的文字 ');
assert.equal(items[0].note,'自己补充的文字');
assert.equal(items[0].version,2);
items=saveFeelingRecord(items,legacy.date,'还好',legacy.nextStep);
assert.equal(items[0].note,'自己补充的文字','Omitted note must not erase a prior diary entry');
items=saveFeelingRecord(items,legacy.date,'还好',legacy.nextStep,'');
assert.equal(items[0].note,'','Explicit empty note clears it');
assert.equal(items[0].nextStep,legacy.nextStep);
assert.throws(()=>saveFeelingRecord(items,'2026-02-30','还好'));
assert.equal(readFeelingRecords([{...legacy,date:'2026-02-30'}]).length,0);
assert.notEqual(feelingStorageKey(4),feelingStorageKey(6));
assert.equal(feelingStorageKey(null),'');
console.log('Diary legacy compatibility, note revisions, explicit clearing, calendar validation and account keys passed.');

const {default:fs}=await import('node:fs');const {default:ts}=await import('typescript');const {transform}=await import('esbuild');
const view=fs.readFileSync('src/appearance/V13Today.vue','utf8').split('<script setup lang="ts">')[1].split('</script>')[0],ast=ts.createSourceFile('today.ts',view,ts.ScriptTarget.Latest,true);
const n=ast.statements.filter(ts.isVariableStatement).flatMap(s=>[...s.declarationList.declarations]).find(n=>n.name.getText(ast)==='chooseStep');const code=(await transform('const chooseStep='+n.initializer.getText(ast),{loader:'ts'})).code;
for(const success of [true,false]){const panel={value:'next'},feeling={value:'还好'},saved=[],events=[];const choose=new Function('recordFeeling','feeling','emit','panel',code+';return chooseStep;')((...args)=>{saved.push(args);return success;},feeling,event=>events.push(event),panel);choose('先观察');assert.deepEqual(saved,[['还好','先观察']]);assert.equal(panel.value,success?'today':'next');assert.deepEqual(events,[]);}
console.log('PASS actual observation action: records observation separately from no-arrangement; failed save stays on task; no health navigation or AI call');
