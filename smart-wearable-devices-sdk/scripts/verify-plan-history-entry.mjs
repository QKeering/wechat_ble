import assert from 'node:assert/strict';
import fs from 'node:fs';
import ts from 'typescript';
import {transform} from 'esbuild';
import {parse} from '@vue/compiler-sfc';
import {compile} from '@vue/compiler-dom';
import * as Vue from 'vue';
import {renderToString} from '@vue/server-renderer';
const source=fs.readFileSync('src/appearance/V2SmallPlan.vue','utf8'),descriptor=parse(source).descriptor,ast=ts.createSourceFile('plan.ts',descriptor.scriptSetup.content,ts.ScriptTarget.Latest,true);
async function actual(name,d){const n=ast.statements.find(n=>ts.isFunctionDeclaration(n)&&n.name.text===name);return new Function(...Object.keys(d),(await transform(n.getText(ast),{loader:'ts'})).code+';return '+name)(...Object.values(d));}
const render=new Function('Vue',compile(descriptor.template.content,{mode:'function',isCustomElement:t=>['view','text'].includes(t)}).code)(Vue);
for(const items of [[],[{id:'qa',title:'existing arrangement',state:'active'}],[{id:'unknown',title:'unknown arrangement',state:'unknown'}]]){
 let actions=0;const app=Vue.createSSRApp({render,setup:()=>({historyMode:true,displayStyle:{},motionClass:'',review:false,closePlan:()=>actions++,ready:true,busy:false,message:'',items,visiblePlans:items,historyFilters:[['all','全部']],historyFilter:'all',pending:null,selected:null,title:'',openPlanFromHistory:()=>actions++,startDraft:()=>actions++,openReminderManagement:()=>actions++,openFeedback:()=>actions++,openWeekReview:()=>actions++})});app.config.warnHandler=()=>{};app.component('V13Header',{render:()=>null});const html=await renderToString(app);assert.equal(html.includes('existing arrangement'),items.some(p=>p.title==='existing arrangement'));assert.equal(html.includes('还没有确认的安排'),!items.length);assert.ok(html.includes('先预览一个安排'));assert.equal(html.includes('<textarea'),false);assert.equal(actions,0);if(items.some(p=>p.state==='unknown'))assert.ok(html.includes('状态待核对'));
}
const historyMode={value:false};const handle=await actual('handleBack',{props:{historyFirst:true,review:false},historyMode});assert.equal(handle(),true);assert.equal(historyMode.value,true);assert.equal(handle(),false);
for(const ready of [false,true]){let selected;const d={ready:{value:ready},busy:{value:false},pending:{value:null},historyMode:{value:true},select:p=>selected=p};await (await actual('openPlanFromHistory',d))({id:'qa'});assert.equal(selected?.id,ready?'qa':undefined);assert.equal(d.historyMode.value,!ready);}
console.log('PASS actual P043 history-first template: empty/existing lists precede explicit new draft; no render-time writes, selected plan enters editor and back restores list/filter context');

{
 const parent=fs.readFileSync('src/pagesA/mines/v2Center.vue','utf8');assert.ok(parent.includes(':history-first="!review"'));assert.ok(parent.includes('ref="planPanel"'));
 const script=parent.split('<script setup lang="ts">')[1].split('</script>')[0],tree=ts.createSourceFile('center.ts',script,ts.ScriptTarget.Latest,true),node=tree.statements.find(n=>ts.isFunctionDeclaration(n)&&n.name.text==='innerBack');
 const code=(await transform(node.getText(tree),{loader:'ts'})).code;
 for(const handled of [false,true])assert.equal(new Function('section','planPanel','editingReviewPlan',code+';return innerBack();')({value:'plans'},{value:{handleBack:()=>handled}},{value:null}),handled);
}
console.log('PASS actual parent hardware/header back delegates plan detail to existing history view before leaving page');
