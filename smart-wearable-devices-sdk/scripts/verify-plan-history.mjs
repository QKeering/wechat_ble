import assert from 'node:assert/strict';
import fs from 'node:fs';
import ts from 'typescript';
import {transform} from 'esbuild';
const code=(await transform(fs.readFileSync('src/appearance/planHistory.ts','utf8').replace(/^import .*;\s*$/gm,'').replace('export type','type').replace('export function','function'),{loader:'ts'})).code;
const matches=new Function(code+';return planInHistory;')();
const now=new Date(2026,10,5,12).getTime(),plan=(day,state='active')=>({scheduledAt:new Date(2026,10,day,9).toISOString(),state});
assert.equal(matches(plan(6),'upcoming',now),true);assert.equal(matches(plan(6,'stopped'),'upcoming',now),false);assert.equal(matches(plan(4),'history',now),true);assert.equal(matches(plan(5),'today',now),true);assert.equal(matches(plan(6),'today',now),false);assert.equal(matches(plan(6,'stopped'),'stopped',now),true);assert.equal(matches({scheduledAt:'bad'},'history',now),false);
const source=fs.readFileSync('src/appearance/V2SmallPlan.vue','utf8').split('<script setup lang="ts">')[1].split('</script>')[0];
const ast=ts.createSourceFile('plan.ts',source,ts.ScriptTarget.Latest,true),node=ast.statements.find(n=>ts.isFunctionDeclaration(n)&&n.name.text==='load');
const loadCode=(await transform(node.getText(ast),{loader:'ts'})).code;
const ref=value=>({value});
for(const filter of ['history','invalid']){
 const deps={checkCurrentPlan:()=>{},owner:()=> 'qa',generation:0,busy:ref(false),message:ref(''),ready:ref(false),planRequest:async()=>({items:[],feedback:[]}),items:ref([]),history:ref([]),selected:ref(null),select:()=>{},initialDraft:{historyFilter:filter,selected:null,title:'draft',day:'2026-11-05',time:'09:00',minutes:'10',execution:'',feeling:'',pending:null,stage:'edit',preview:null},historyFilter:ref('all'),historyFilters:[['all','全部'],['history','历史']],title:ref(''),day:ref(''),time:ref(''),minutes:ref(''),execution:ref(''),feeling:ref(''),pending:ref(null),stage:ref('edit'),preview:ref(null)};
 await new Function(...Object.keys(deps),loadCode+';return load;')(...Object.values(deps))();assert.equal(deps.historyFilter.value,filter==='history'?'history':'all');assert.equal(deps.title.value,'draft');
}
console.log('PASS actual Mini plan filters and draft load: local day/history/stopped states, stored filter restored with input, unknown filter resets safely');

for(const status of ['done','skipped','skip',null,undefined]){const plan={id:'qa',title:'QA',scheduledAt:new Date().toISOString(),state:'active',durationMinutes:10,executionStatus:status};assert.equal(matches(plan,'done'),status==='done');assert.equal(matches(plan,'skipped'),status==='skipped');}
console.log('PASS Mini execution history filters distinguish done/skipped from no-feedback/null/missing');
