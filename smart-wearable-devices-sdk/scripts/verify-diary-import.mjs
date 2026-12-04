import assert from 'node:assert/strict';
import fs from 'node:fs';
import ts from 'typescript';
import {transform} from 'esbuild';
const source=fs.readFileSync('src/pagesA/mines/components/V2BodyDiary.vue','utf8').split('<script setup lang="ts">')[1].split('</script>')[0];
const ast=ts.createSourceFile('diary.ts',source,ts.ScriptTarget.Latest,true);
const code=(await transform(ast.statements.filter(n=>ts.isFunctionDeclaration(n)&&['keepDraft','restore','importLocal'].includes(n.name.text)).map(n=>n.getText(ast)).join('\n'),{loader:'ts'})).code;
const ref=value=>({value});
for(const outcome of ['cancel','confirm','error','account','new']){
 let session='original';const date=ref('2026-11-05'),items=ref(outcome==='new'?[]:[{date:date.value,feeling:'还可以',note:'account',version:2}]);
 const d={date,items,current:{get value(){return items.value.find(r=>r.date===date.value)}},drafts:{},feeling:ref('说不清'),note:ref('unsaved'),formVersion:ref(outcome==='new'?0:2),pending:ref(null),ready:ref(true),busy:ref(false),message:ref(''),owner:()=>session,uni:{showModal:async()=>{assert.equal(d.busy.value,true);if(outcome==='error')throw Error();if(outcome==='account')session='other';return {confirm:outcome!=='cancel'};}}};
 const api=new Function(...Object.keys(d),'let generation=0;'+code+';return {importLocal};')(...Object.values(d));
 await api.importLocal({date:date.value,feeling:'有些累',note:'local'});
 assert.equal(d.feeling.value,['confirm','new'].includes(outcome)?'有些累':'说不清');
 assert.equal(d.note.value,['confirm','new'].includes(outcome)?'local':'unsaved');
 assert.equal(items.value[0]?.note,outcome==='new'?undefined:'account');
 if(outcome!=='account')assert.equal(d.busy.value,false);
}
console.log('PASS diary local import: replacement confirmation, cancellation, modal failure, account guard, account record unchanged until explicit save');
const date=ref('2026-11-05'),retained={feeling:'还可以',note:'pending',version:2,pending:{date:date.value,feeling:'还可以',note:'pending',version:2}};
const targetDate='2026-11-04';const d={date,items:ref([]),current:ref(undefined),drafts:{[targetDate]:retained},feeling:ref(''),note:ref(''),formVersion:ref(0),pending:ref(null),ready:ref(true),busy:ref(false),message:ref(''),owner:()=> 'same',uni:{showModal:async()=>{throw Error('must not open')}}};
const api=new Function(...Object.keys(d),'let generation=0;'+code+';return {importLocal};')(...Object.values(d));
await api.importLocal({date:targetDate,feeling:'有些累'});assert.equal(d.drafts[targetDate],retained);assert.match(d.message.value,/尚未确认/);assert.equal(d.busy.value,false);
console.log('PASS pending target save cannot be replaced by local import');
