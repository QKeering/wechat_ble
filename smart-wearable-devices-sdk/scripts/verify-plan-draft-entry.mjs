import assert from 'node:assert/strict';
import fs from 'node:fs';
import ts from 'typescript';
import {transform} from 'esbuild';
const source=fs.readFileSync('src/appearance/V2SmallPlan.vue','utf8').split('<script setup lang="ts">')[1].split('</script>')[0],ast=ts.createSourceFile('plan.ts',source,ts.ScriptTarget.Latest,true);
async function actual(name,d){const n=ast.statements.find(n=>ts.isFunctionDeclaration(n)&&n.name.text===name);const code=(await transform(n.getText(ast),{loader:'ts'})).code;return new Function(...Object.keys(d),code+';return '+name)(...Object.values(d));}
const ref=value=>({value});
for(const frozen of [false,true]){
 const d=Object.fromEntries(['historyFilter','selected','title','day','time','minutes','execution','feeling','pending','stage','preview','draftVisible'].map(key=>[key,ref(null)]));d.historyFilters=[['all','全部']];
 const draft={historyFilter:'all',selected:null,title:'retained draft',day:'2099-01-01',time:'12:30',minutes:'20',execution:'',feeling:'note',pending:frozen?{path:'',body:{operationKey:'original'}}:null,stage:'edit',preview:null};
 (await actual('restoreDraft',d))(draft);assert.equal(d.title.value,draft.title);assert.equal(d.draftVisible.value,true);assert.deepEqual(d.pending.value,draft.pending);if(frozen)assert.notEqual(d.pending.value,draft.pending);
 const loadDeps={...d,owner:()=> 'qa',generation:0,busy:ref(false),message:ref(''),ready:ref(true),planRequest:async()=>({items:[]}),items:ref(['old']),history:ref(['old']),initialDraft:draft,checkCurrentPlan:()=>{throw Error('must not accept malformed read');}};
 await (await actual('load',loadDeps))();assert.equal(loadDeps.ready.value,false);assert.deepEqual(loadDeps.items.value,['old']);assert.equal(loadDeps.title.value,'retained draft');assert.ok(loadDeps.message.value.includes('未完整返回'));
}
for(const name of ['previewPlan','newPlan']){const d={ready:ref(false),busy:ref(false),pending:ref(null)};await (await actual(name,d))();}
console.log('PASS actual plan retained-draft restore: pre-read copy/pending visible, incomplete read cannot clear draft or enable writes, unverified preview/new-plan blocked');

{
 const n=ast.statements.find(n=>ts.isExpressionStatement(n)&&n.getText(ast).startsWith('watch(owner,'));const code=(await transform(n.getText(ast),{loader:'ts'})).code;
 const order=[],draft={title:'retained'};const d=Object.fromEntries(['historyMode','draftVisible','conflictingPlan','historyFilter','stage','preview','day','time','minutes','items','history','selected','pending','title','feeling','execution'].map(key=>[key,ref(null)]));
 Object.assign(d,{watch:(owner,fn)=>fn(),owner:()=> 'qa',props:{review:false},readPlanDraft:()=>draft,localDate:()=> '2026-11-05',restoreDraft:v=>{assert.equal(v,draft);order.push('restore');},load:()=>order.push('load')});
 new Function(...Object.keys(d),'let initialDraft=null;'+code)(...Object.values(d));assert.deepEqual(order,['restore','load']);
}
console.log('PASS actual plan account-entry watcher restores retained draft before starting account read');

{
 const {parse}=await import('@vue/compiler-sfc');const {compile}=await import('@vue/compiler-dom');const Vue=await import('vue');const {renderToString}=await import('@vue/server-renderer');
 const descriptor=parse(fs.readFileSync('src/appearance/V2SmallPlan.vue','utf8')).descriptor;
 const render=new Function('Vue',compile(descriptor.template.content,{mode:'function',isCustomElement:t=>['view','text'].includes(t)}).code)(Vue);
 let actions=0;const app=Vue.createSSRApp({render,setup:()=>({historyMode:false,editSummary:()=>actions++,closePlan:()=>{},displayStyle:{},motionClass:'',review:false,selected:null,stage:'summary',message:'',conflictingPlan:null,ready:true,busy:false,historyOpen:false,items:[],visiblePlans:[],draftVisible:false,pending:null,title:'',day:'2099-01-01',time:'21:30',minutes:'10',emit:()=>actions++,openWeekReview:()=>actions++})});app.config.warnHandler=()=>{};app.component('V13Header',{render:()=>null});
 const html=await renderToString(app);assert.ok(html.includes('调整内容与时间'));assert.ok(html.includes('草稿尚未保存'));assert.equal(html.includes('<textarea'),false);assert.equal(actions,0);
 assert.ok(source.includes("ref<'summary'|'edit'|'preview'|'receipt'>('summary')"));
}
console.log('PASS actual P004 summary template: draft arrangement first, explicit edit CTA, no premature editor or write');

for(const condition of ['ready','loading','busy','pending']){const d={ready:ref(condition!=='loading'),busy:ref(condition==='busy'),pending:ref(condition==='pending'?{body:{operationKey:'retained'}}:null),stage:ref('summary')};await (await actual('editSummary',d))();assert.equal(d.stage.value,condition==='ready'?'edit':'summary');}
console.log('PASS P004 explicit summary edit: ready-only, loading/busy/pending leave summary and original request intact');
