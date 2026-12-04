import assert from 'node:assert/strict';
import fs from 'node:fs';
import ts from 'typescript';
import {transform} from 'esbuild';
const source=fs.readFileSync('src/pagesA/mines/components/V2ReminderList.vue','utf8').split('<script setup lang="ts">')[1].split('</script>')[0];
const ast=ts.createSourceFile('reminders.ts',source,ts.ScriptTarget.Latest,true);
const ref=value=>({value});
const code=await transform(ast.statements.find(n=>ts.isFunctionDeclaration(n)&&n.name?.text==='load').getText(ast),{loader:'ts',target:'es2022'});
for(const scenario of ['empty','one','cancelled','truncated','malformed','failed','switched']){
 const d={busy:ref(false),ready:ref(false),message:ref(''),items:ref([]),owner:()=> 'A',planRequest:async()=>{if(scenario==='failed')throw Error('offline');if(scenario==='switched')d.owner=()=> 'B';return {itemsTruncated:scenario==='truncated',items:scenario==='empty'?[]:scenario==='malformed'?[{id:'invalid'}]:[{id:'a'.repeat(32),title:'QA plan',state:scenario==='cancelled'?'cancelled':'active',version:2}]};}};
 const run=new Function('d',`let generation=0;const user={token:'QA'};const {busy,ready,message,items,planRequest}=d;const owner=()=>d.owner();${code.code};return load;`)(d);
 await run();assert.equal(d.busy.value,false);
 assert.equal(d.ready.value,['empty','one','cancelled','truncated'].includes(scenario));
 if(scenario==='truncated')assert.ok(d.message.value.includes('部分计划'));
 if(scenario==='cancelled')assert.equal(d.items.value[0].state,'cancelled');
 if(scenario==='one')assert.equal(d.items.value[0].title,'QA plan');
 if(['failed','malformed'].includes(scenario))assert.ok(d.message.value);
 if(scenario==='switched')assert.deepEqual(d.items.value,[]);
}
console.log('PASS actual reminder plan list: empty and saved plans, malformed response, network failure and switched-account isolation');
for(const entry of [
 {id:'a'.repeat(32),title:'QA',state:'active'},
 {id:'a'.repeat(32),title:'QA',state:'active',version:0},
 {id:'a'.repeat(32),title:' ',state:'active',version:1}
]){
 const busy=ref(false),ready=ref(false),message=ref(''),items=ref([]);
 const run=new Function('busy','ready','message','items','planRequest',`let generation=0;const user={token:'QA'};const owner=()=> 'QA';${code.code};return load;`)(busy,ready,message,items,async()=>({items:[entry]}));
 await run();assert.equal(ready.value,false);assert.ok(message.value);assert.deepEqual(items.value,[]);
}
console.log('PASS missing/zero plan versions and blank titles are not rendered as selectable reminder records');
for(const extra of [{items:[{id:{toString:()=> 'a'.repeat(32)},title:'QA',state:'active',version:1}]},{items:[],itemsTruncated:'false'}]){
 const state={busy:ref(false),ready:ref(false),message:ref(''),items:ref([{id:'b'.repeat(32),title:'retained',version:1,state:'active'}])};
 const run=new Function('busy','ready','message','items','planRequest',`let generation=0;const user={token:'QA'};const owner=()=> 'QA';${code.code};return load;`)(state.busy,state.ready,state.message,state.items,async()=>extra);
 await run();assert.equal(state.ready.value,false);assert.equal(state.items.value[0].title,'retained');assert.ok(state.message.value);
}
console.log('PASS reminder cancelled/truncated lists stay readable; coerced identities and invalid completeness flags preserve existing records but disable navigation');

{const busy=ref(false),ready=ref(false),message=ref(''),items=ref([]);let calls=0;await new Function('busy','ready','message','items','planRequest',`let generation=0;const user={token:''},owner=()=> 'QA';${code.code};return load;`)(busy,ready,message,items,async()=>{calls++;})();assert.equal(calls,0);assert.match(message.value,/登录/);assert.equal(ready.value,false);}
console.log('PASS logged-out reminder list makes no account request and explains login requirement');
