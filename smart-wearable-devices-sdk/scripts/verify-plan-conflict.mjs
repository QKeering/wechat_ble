import assert from 'node:assert/strict';
import fs from 'node:fs';
import ts from 'typescript';
import {transform} from 'esbuild';
const source=fs.readFileSync('src/appearance/V2SmallPlan.vue','utf8').split('<script setup lang="ts">')[1].split('</script>')[0];
const ast=ts.createSourceFile('plan.ts',source,ts.ScriptTarget.Latest,true);
async function actual(name,d){const node=ast.statements.find(n=>ts.isFunctionDeclaration(n)&&n.name.text===name);const code=(await transform(node.getText(ast),{loader:'ts'})).code;return new Function(...Object.keys(d),code+';return '+name)(...Object.values(d));}
const ref=value=>({value});
for(const mode of ['same','changed','missing','pending']){
 const old={id:'qa',version:2,title:'saved title'},fresh={...old,version:mode==='same'?2:3,title:'server title'};
 const d={selected:ref(old),items:ref(mode==='missing'?[]:[fresh]),conflictingPlan:ref(null),ready:ref(true),pending:ref(mode==='pending'?{body:{operationKey:'frozen'}}:null),message:ref('')};
 await (await actual('checkCurrentPlan',d))();assert.equal(d.selected.value.version,2);assert.equal(d.ready.value,mode==='same'||mode==='pending');assert.equal(d.conflictingPlan.value?.version||null,['changed','pending'].includes(mode)?3:null);if(mode!=='same')assert.ok(d.message.value.includes('原输入'));
}
for(const frozen of [false,true]){let selected=null;const d={conflictingPlan:ref({id:'qa',version:3}),busy:ref(false),pending:ref(frozen?{}:null),select:value=>selected=value,preview:ref({title:'unsaved'}),message:ref('')};(await actual('adoptCurrentPlan',d))();assert.equal(selected?.version||null,frozen?null:3);assert.equal(d.preview.value===null,!frozen);}
const d={owner:()=> 'qa',generation:0,busy:ref(false),message:ref(''),ready:ref(false),planRequest:async()=>({items:[{id:'qa',version:2}],feedback:[]}),items:ref([]),history:ref([]),selected:ref({id:'qa',version:2}),initialDraft:null,props:{},checkCurrentPlan:()=>{},select:()=>{throw Error('Reload must not overwrite editor');}};
await (await actual('load',d))();assert.equal(d.ready.value,true);
console.log('PASS actual Mini plan reload: no implicit select/overwrite; changed/missing version held, frozen retry retained, explicit discard required and blocked for pending request');

for(const mode of ['same','changed','missing','read-failed']){
 const saved={id:'a'.repeat(32),version:3,title:'confirmed',scheduledAt:'2099-11-02T01:00:00Z',durationMinutes:20,state:'active',updatedAt:'2026-11-06T01:00:00Z'};
 const d={busy:ref(false),ready:ref(true),owner:()=> 'qa',pending:ref({path:'',body:{...saved,version:2,operationKey:'original'}}),props:{review:false},preview:ref(null),selected:ref({id:saved.id,version:2}),live:true,items:ref([]),conflictingPlan:ref(null),message:ref(''),stage:ref('preview'),planRequest:async()=>saved};
 d.select=p=>{d.selected.value=p;d.ready.value=true;d.stage.value='edit';};
 d.load=async()=>{assert.equal(d.selected.value.version,3,'ack must become base before reload');if(mode==='read-failed'){d.ready.value=false;d.message.value='读取失败';return;}d.items.value=mode==='missing'?[]:[{...saved,version:mode==='changed'?4:3}];(await actual('checkCurrentPlan',d))();};
 await (await actual('save',d))();
 assert.equal(d.selected.value.version,3);assert.equal(d.conflictingPlan.value?.version||null,mode==='changed'?4:null);assert.equal(d.ready.value,mode==='same');assert.equal(d.pending.value,null);assert.equal(d.stage.value,'receipt');assert.ok(d.message.value.startsWith('计划已保存到账号'));if(mode!=='same')assert.ok(d.message.value.includes('；'));
}
console.log('PASS actual save acknowledgement: newer/missing/read-failed refresh cannot silently replace base or erase conflict; confirmed write retained separately from refresh state');
