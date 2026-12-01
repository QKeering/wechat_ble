import assert from 'node:assert/strict';
import fs from 'node:fs';
import ts from 'typescript';
import {transform} from 'esbuild';
const source=fs.readFileSync('src/pagesA/mines/components/V2BodyDiary.vue','utf8').split('<script setup lang="ts">')[1].split('</script>')[0],ast=ts.createSourceFile('diary.ts',source,ts.ScriptTarget.Latest,true);
const node=ast.statements.find(n=>ts.isFunctionDeclaration(n)&&n.name.text==='save'),code=(await transform(node.getText(ast),{loader:'ts'})).code;
const ref=value=>({value});
for(const kind of ['valid','missing','date','version','feeling','note','time','offline']){
 const request={date:'2026-11-05',feeling:'还可以',note:'  retained note  ',version:2};
 const saved={date:request.date,feeling:request.feeling,note:request.note.trim(),version:3,updatedAt:'2026-11-05T00:00:00Z'};
 if(kind==='date')saved.date='2026-11-04';if(kind==='version')saved.version=2;if(kind==='feeling')saved.feeling='说不清';if(kind==='note')saved.note='different';if(kind==='time')saved.updatedAt='invalid';
 let restored=0,kept=0;
 const d={ready:ref(true),busy:ref(false),date:ref(request.date),feeling:ref(request.feeling),note:ref(request.note),formVersion:ref(2),pending:ref(null),items:ref([{date:request.date,version:2}]),drafts:{[request.date]:{...request}},message:ref(''),generation:0,keepDraft:()=>kept++,restore:()=>restored++,diaryRequest:async value=>{assert.deepEqual(value,request);if(kind==='offline')throw Error('offline');return kind==='missing'?null:saved;}};
 await new Function(...Object.keys(d),code+';return save;')(...Object.values(d))();assert.equal(d.busy.value,false);assert.equal(kept,1);
 if(kind==='valid'){assert.equal(d.pending.value,null);assert.equal(d.drafts[request.date],undefined);assert.equal(d.items.value[0].version,3);assert.equal(restored,1);assert.ok(d.message.value.includes('已保存到账号'));}
 else{assert.deepEqual(d.pending.value,request);assert.ok(d.drafts[request.date]);assert.equal(d.items.value[0].version,2);assert.equal(restored,0);assert.ok(!d.message.value.includes('已保存到账号'));}
}
console.log('PASS actual P013 save: exact date/content/next-version/timestamp receipt required; mismatch/offline retains frozen request, base record and draft');

const declaration=ast.statements.filter(ts.isVariableStatement).flatMap(n=>[...n.declarationList.declarations]).find(n=>n.name.getText(ast)==='scopeReady');
const eligibility=(await transform('const '+declaration.getText(ast)+';',{loader:'ts'})).code;
for(const state of ['saved','unready','busy','pending','missing','edited-note','edited-feeling']){
 const d={computed:f=>({get value(){return f();}}),ready:ref(state!=='unready'),busy:ref(state==='busy'),pending:ref(state==='pending'?{}:null),current:ref(state==='missing'?null:{feeling:'还可以',note:'saved'}),feeling:ref(state==='edited-feeling'?'说不清':'还可以'),note:ref(state==='edited-note'?'unsaved':'saved')};
 const available=new Function(...Object.keys(d),eligibility+';return scopeReady.value;')(...Object.values(d));assert.equal(available,state==='saved');
}
console.log('PASS actual P013 scope eligibility: saved matching record only; unverified, edited and pending content cannot be handed off');
