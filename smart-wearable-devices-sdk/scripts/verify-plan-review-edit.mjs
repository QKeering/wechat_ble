import assert from 'node:assert/strict';
import fs from 'node:fs';
import ts from 'typescript';
import {transform} from 'esbuild';
const script=fs.readFileSync('src/appearance/V2SmallPlan.vue','utf8').split('<script setup lang="ts">')[1].split('</script>')[0];
const ast=ts.createSourceFile('plan.ts',script,ts.ScriptTarget.Latest,true);
async function actual(name,d){const n=ast.statements.find(n=>ts.isFunctionDeclaration(n)&&n.name.text===name);return new Function(...Object.keys(d),(await transform(n.getText(ast),{loader:'ts'})).code+';return '+name)(...Object.values(d));}
const ref=value=>({value});
const draftCode=(await transform(fs.readFileSync('src/appearance/planDraft.ts','utf8'),{loader:'ts',format:'cjs'})).code;
const module={exports:{}};new Function('module','exports',draftCode)(module,module.exports);
const {readPlanDraft,keepPlanDraft}=module.exports;
readPlanDraft('owner',true);keepPlanDraft('owner',true,{feeling:'retained feedback'});
keepPlanDraft('owner',false,{title:'unrelated draft'});
readPlanDraft('owner',false,'target');keepPlanDraft('owner',false,{title:'target edit'},'target');
assert.equal(readPlanDraft('owner',true).feeling,'retained feedback');
assert.equal(readPlanDraft('owner',false).title,'unrelated draft');
assert.equal(readPlanDraft('owner',false,'target').title,'target edit');
assert.equal(readPlanDraft('other',false,'target'),null);
const current={id:'target',version:5,title:'fresh'};
for(const found of [true,false]){
 let chosen=null;
 const d={owner:()=> 'qa',generation:0,busy:ref(false),message:ref(''),ready:ref(false),planRequest:async()=>({items:[{id:'other'},...(found?[current]:[])],feedback:[]}),items:ref([]),history:ref([]),selected:ref(null),initialDraft:null,props:{initialPlan:{id:'target',version:2}},select:p=>{chosen=p;},checkCurrentPlan:()=>{}};
 await(await actual('load',d))();assert.equal(chosen?.id,found?'target':undefined);assert.equal(chosen?.version,found?5:undefined);assert.equal(d.ready.value,found);if(!found)assert.ok(d.message.value.includes('原计划未在账号中找到'));
}
for(const blocked of ['unready','busy','pending','missing','none']){
 let value=null;const selected={id:'target',version:5};const d={ready:ref(blocked!=='unready'),busy:ref(blocked==='busy'),pending:ref(blocked==='pending'?{}:null),selected:ref(blocked==='missing'?null:selected),emit:(event,p)=>{assert.equal(event,'edit');value=p;}};
 (await actual('editOriginalPlan',d))();assert.equal(value?.id,blocked==='none'?'target':undefined);if(value)assert.notEqual(value,selected);
}
const parent=fs.readFileSync('src/pagesA/mines/v2Center.vue','utf8').split('<script setup lang="ts">')[1].split('</script>')[0];
const tree=ts.createSourceFile('center.ts',parent,ts.ScriptTarget.Latest,true),node=tree.statements.find(n=>ts.isFunctionDeclaration(n)&&n.name.text==='innerBack');
const code=(await transform(node.getText(tree),{loader:'ts'})).code;
const editing=ref(current);const back=new Function('section','planPanel','editingReviewPlan',code+';return innerBack;')(ref('plans'),ref({handleBack:()=>false}),editing);
assert.equal(back(),true);assert.equal(editing.value,null);assert.equal(back(),false);
console.log('PASS P005 edit-original flow: account-scoped separate drafts, exact fresh target or explicit missing state, pending/read guards, hardware return to feedback');
