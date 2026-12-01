import assert from 'node:assert/strict';
import fs from 'node:fs';
import ts from 'typescript';
import {transform} from 'esbuild';
const helper=(await transform(fs.readFileSync('src/appearance/planFeedback.ts','utf8'),{loader:'ts',format:'esm'})).code;
const {matchesCancelledPlan}=await import('data:text/javascript;base64,'+Buffer.from(helper).toString('base64'));
const source=fs.readFileSync('src/appearance/V2SmallPlan.vue','utf8').split('<script setup lang="ts">')[1].split('</script>')[0],ast=ts.createSourceFile('plan.ts',source,ts.ScriptTarget.Latest,true);
const fn=async name=>(await transform(ast.statements.find(n=>ts.isFunctionDeclaration(n)&&n.name.text===name).getText(ast),{loader:'ts'})).code;
const code=await fn('save'),modal=await fn('cancelPlan'),ref=value=>({value});
const plan={id:'a'.repeat(32),version:3,title:'saved title',scheduledAt:'2026-11-01T01:00:00Z',durationMinutes:240,state:'active'};
const receipt={...plan,version:4,state:'cancelled',updatedAt:'2026-11-06T01:00:00Z'};
for(const mode of ['success','offline','wrong-version','wrong-state','wrong-title']){
 const calls=[];let loaded=0;
 const d={busy:ref(false),ready:ref(true),owner:()=> 'qa',pending:ref(null),props:{review:false},preview:ref({title:'UNCONFIRMED preview'}),selected:ref({...plan}),title:ref('UNCONFIRMED title'),day:ref('2099-11-01'),time:ref('09:00'),minutes:ref('15'),execution:ref(''),feeling:ref(''),live:true,load:async()=>loaded++,message:ref(''),stage:ref('edit'),matchesCancelledPlan};
 d.select=value=>{d.selected.value=value;d.title.value=value.title;d.minutes.value=String(value.durationMinutes);};
 d.planRequest=async(path,body)=>{calls.push(structuredClone(body));if(mode==='offline')throw Error('offline');return {...receipt,...(mode==='wrong-version'?{version:8}:mode==='wrong-state'?{state:'stopped'}:mode==='wrong-title'?{title:'other'}:{})};};
 const save=new Function(...Object.keys(d),code+';return save;')(...Object.values(d));await save('cancel');
 assert.equal(calls[0].state,'cancelled');assert.equal(calls[0].title,plan.title);assert.equal(calls[0].durationMinutes,240);assert.equal(calls[0].scheduledAt,plan.scheduledAt);assert.equal(d.title.value,'UNCONFIRMED title');assert.equal(d.minutes.value,'15');
 if(mode==='success'){assert.equal(d.pending.value,null);assert.equal(d.selected.value.version,4);assert.equal(loaded,1);assert.ok(d.message.value.includes('计划已取消'));}
 else{assert.ok(d.pending.value);assert.equal(d.selected.value.version,3);assert.equal(loaded,0);await save(false);assert.deepEqual(calls[1],calls[0]);}
}
for(const mode of ['confirm','dismiss','account-change','version-change']){
 let saved=null,owner='qa';const selected=ref({...plan});const d={ready:ref(true),selected,busy:ref(false),pending:ref(null),live:true,owner:()=>owner,uni:{showModal:async()=>{if(mode==='account-change')owner='other';if(mode==='version-change')selected.value.version++;return {confirm:mode!=='dismiss'};}},save:async action=>saved=action};
 await new Function(...Object.keys(d),modal+';return cancelPlan;')(...Object.values(d))();assert.equal(saved,mode==='confirm'?'cancel':null);
}
console.log('PASS actual Mini cancellation: saved snapshot, mismatched/offline frozen retry, unconfirmed edits preserved, modal dismissal/account/version changes cause no write');
