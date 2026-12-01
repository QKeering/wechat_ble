import assert from 'node:assert/strict';
import fs from 'node:fs';
import ts from 'typescript';
import {transform} from 'esbuild';
const helper=(await transform(fs.readFileSync('src/appearance/planFeedback.ts','utf8'),{loader:'ts',format:'esm'})).code;
const {matchesPlanFeedback,planExecutionLabel}=await import('data:text/javascript;base64,'+Buffer.from(helper).toString('base64'));
const source=fs.readFileSync('src/appearance/V2SmallPlan.vue','utf8').split('<script setup lang="ts">')[1].split('</script>')[0],ast=ts.createSourceFile('plan.ts',source,ts.ScriptTarget.Latest,true),fn=ast.statements.find(n=>ts.isFunctionDeclaration(n)&&n.name.text==='save'),code=(await transform(fn.getText(ast),{loader:'ts'})).code;
const ref=value=>({value});const body={operationKey:'original-request',id:'qa',version:3,execution:'not_done',feeling:'user note'},receipt={kind:'feedback',planId:'qa',planVersion:3,execution:'not_done',feeling:'user note',recordedAt:'2026-11-05T01:00:00Z'};
for(const result of [receipt,{}, {...receipt,planId:'other'},{...receipt,planVersion:4},{...receipt,execution:'done'},{...receipt,feeling:'other'},{...receipt,recordedAt:'invalid'}]){
 let loaded=0;const d={busy:ref(false),ready:ref(true),owner:()=> 'qa',pending:ref({path:'/feedback',body:{...body}}),props:{review:true},preview:ref(null),selected:ref({id:'qa',version:3}),execution:ref('not_done'),feeling:ref('user note'),planRequest:async()=>result,live:true,load:async()=>loaded++,select:()=>{throw Error('Feedback must not replace plan');},message:ref(''),stage:ref('edit'),matchesPlanFeedback};
 await new Function(...Object.keys(d),code+';return save;')(...Object.values(d))();const valid=result===receipt;assert.equal(d.pending.value===null,valid);assert.equal(loaded,valid?1:0);assert.equal(d.selected.value.version,3);if(!valid){assert.deepEqual(d.pending.value.body,body);assert.ok(d.message.value.includes('原请求'));}
}
for(const [value,label] of [['done','做了'],['not_done','暂时没做'],['skip','暂不反馈'],[undefined,'执行状态待核对'],['unknown','执行状态待核对']])assert.equal(planExecutionLabel(value),label);
console.log('PASS actual feedback save: matching plan/version/execution/note/time receipt only; mismatch retains frozen request and selected plan, unknown history not inferred as skip');

for(const execution of ['skip','skipped']){
 const requestBody={...body,execution},result={...receipt,execution};let loaded=0;
 const d={busy:ref(false),ready:ref(true),owner:()=> 'qa',pending:ref({path:'/feedback',body:requestBody}),props:{review:true},preview:ref(null),selected:ref({id:'qa',version:3}),execution:ref(execution),feeling:ref('user note'),planRequest:async()=>result,live:true,load:async()=>loaded++,select:()=>{},message:ref(''),stage:ref('edit'),matchesPlanFeedback};
 await new Function(...Object.keys(d),code+';return save;')(...Object.values(d))();assert.equal(d.pending.value,null);assert.equal(loaded,1);assert.equal(matchesPlanFeedback({...result,execution:execution==='skip'?'skipped':'skip'},requestBody),false);
}
assert.equal(planExecutionLabel('skipped'),'跳过这次');assert.equal(planExecutionLabel('skip'),'暂不反馈');
console.log('PASS explicit skipped vs no-feedback choice: matching receipts and distinct user labels');
