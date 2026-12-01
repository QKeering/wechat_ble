import assert from 'node:assert/strict';
import fs from 'node:fs';
import ts from 'typescript';
import {transform} from 'esbuild';
async function actual(file,name,d){const script=fs.readFileSync(file,'utf8').split('<script setup lang="ts">')[1].split('</script>')[0],tree=ts.createSourceFile('view.ts',script,ts.ScriptTarget.Latest,true),node=tree.statements.find(n=>ts.isFunctionDeclaration(n)&&n.name.text===name);return new Function(...Object.keys(d),(await transform(node.getText(tree),{loader:'ts'})).code+';return '+name)(...Object.values(d));}
const ref=value=>({value});
const view=ref('history'),day=ref('2026-10-22');
const history=await actual('src/pagesA/mines/components/V2WomenHealth.vue','handleBack',{view,day});
assert.equal(history(),true);assert.equal(view.value,'overview');assert.equal(day.value,'2026-10-22');assert.equal(history(),false);
for(const ready of [false,true])for(const stored of [false,true]){
 let writes=0;const back=await actual('src/pagesA/mines/components/V2WomenSelfReport.vue','handleBack',{ready:ref(ready),draft:()=>{writes++;return stored;}});
 assert.equal(back(),ready&&!stored);assert.equal(writes,ready?1:0);
}
for(const section of ['womenOverview','women'])for(const handled of [false,true]){
 const callback=()=>handled;
 const inner=await actual('src/pagesA/mines/v2Center.vue','innerBack',{section:ref(section),womenPanel:ref({handleBack:callback}),womenSelfPanel:ref({handleBack:callback})});assert.equal(inner(),handled);
}
console.log('PASS actual women header/system return: history returns overview preserving date; self-report persists draft before leaving and failed persistence blocks departure; parent delegates both');
