import assert from 'node:assert/strict';
import fs from 'node:fs';
import ts from 'typescript';
import {transform} from 'esbuild';
const source=fs.readFileSync('src/pagesA/mines/planReminder.vue','utf8').split('<script setup lang="ts">')[1].split('</script>')[0];
const ast=ts.createSourceFile('reminder.ts',source,ts.ScriptTarget.Latest,true),node=ast.statements.find(n=>ts.isFunctionDeclaration(n)&&n.name.text==='save');
const code=await transform(node.getText(ast),{loader:'ts',target:'es2022'});
const helper=(await transform(fs.readFileSync('src/appearance/reminderState.ts','utf8'),{loader:'ts',format:'esm'})).code;
const {validReminderState}=await import('data:text/javascript;base64,'+Buffer.from(helper).toString('base64'));
const receipt={planId:'a'.repeat(32),permission:'not_requested_by_service',sending:'not_started',delivery:'unknown',providerState:'not_configured',savedPlanVersion:4};
const ref=value=>({value}),calls=[];let respond;
const deps={validReminderState,ready:ref(true),busy:ref(false),selected:ref(true),data:ref({version:2,planVersion:4,choice:'not_requested'}),generation:1,owner:()=> 'qa-owner',pending:ref(null),confirm:ref(true),message:ref(''),planId:ref('a'.repeat(32)),live:true,planRequest:async(path,body)=>{calls.push({...body});return new Promise((resolve,reject)=>{respond={resolve,reject};});}};
const save=new Function(...Object.keys(deps),code.code+';return save;')(...Object.values(deps));
const first=save();await save();assert.equal(calls.length,1);respond.reject(Error('offline'));await first;
assert.deepEqual(deps.pending.value,{version:2,planVersion:4,choice:'none'});
const retry=save();assert.deepEqual(calls[1],calls[0]);respond.resolve({...receipt,version:3,planVersion:4,choice:'none'});await retry;
assert.equal(deps.pending.value,null);assert.equal(deps.data.value.choice,'none');
deps.data.value={version:3,planVersion:4,choice:'invalidated'};
const conflict=save();respond.reject(Object.assign(Error('plan changed'),{status:409}));await conflict;
assert.equal(deps.ready.value,false,'Plan conflict requires rereading before another save');
assert.equal(deps.data.value.choice,'invalidated','Conflict must not claim a saved selection');
console.log('PASS actual reminder save: duplicate guard, frozen no-reminder retry, acknowledged state and plan conflict requires reread');

{
 const loadNode=ast.statements.find(n=>ts.isFunctionDeclaration(n)&&n.name.text==='load');const compiled=await transform(loadNode.getText(ast),{loader:'ts'});
 for(const outcome of ['failure','success','malformed']){
  let resolve,reject;const state={validReminderState,planId:ref('a'.repeat(32)),busy:ref(false),ready:ref(true),data:ref({choice:'none',planVersion:1}),selected:ref(true),confirm:ref(true),message:ref(''),pending:ref({version:1,planVersion:1,choice:'none'}),generation:0,owner:()=> 'qa',live:true,planRequest:()=>new Promise((ok,no)=>{resolve=ok;reject=no;})};
  const load=new Function(...Object.keys(state),compiled.code+';return load;')(...Object.values(state));const flight=load();
  assert.equal(state.data.value,null);assert.equal(state.selected.value,false);assert.equal(state.ready.value,false);assert.ok(state.pending.value,'unknown write retained while reading');
  if(outcome==='failure')reject(Error('offline'));else resolve(outcome==='malformed'?{}:{...receipt,choice:'invalidated',version:2,planVersion:2});await flight;
  if(outcome==='success'){assert.equal(state.data.value.choice,'invalidated');assert.equal(state.pending.value,null);assert.equal(state.ready.value,true);}else{assert.equal(state.ready.value,false);assert.equal(state.data.value,null);assert.ok(state.pending.value);assert.ok(state.message.value.includes('状态未确认'));}
 }
}
console.log('PASS actual reminder reload: stale status hidden during read and failure, frozen write retained until fresh receipt');

const chooseNode=ast.statements.find(n=>ts.isFunctionDeclaration(n)&&n.name?.text==='chooseNone');
const chooseCode=(await transform(chooseNode.getText(ast),{loader:'ts'})).code;
for(const mode of ['valid','loading','busy','pending','cancelled','saved']){
 const d={ready:ref(mode!=='loading'),busy:ref(mode==='busy'),pending:ref(mode==='pending'?{choice:'none'}:null),data:ref({choice:mode==='cancelled'?'cancelled':mode==='saved'?'none':'not_requested'}),selected:ref(false),confirm:ref(false)};
 const choose=new Function(...Object.keys(d),chooseCode+';return chooseNone;')(...Object.values(d));choose();assert.equal(d.selected.value,mode==='valid');assert.equal(d.confirm.value,mode==='valid');
}
console.log('PASS direct no-reminder choice: confirmation only, no write; loading/pending/stopped/saved guarded');

for(const result of [{},{...receipt,version:3,planVersion:4,choice:'none',planId:'b'.repeat(32)},{...receipt,version:3,planVersion:4,choice:'invalidated'},{...receipt,version:4,planVersion:4,choice:'none'}]){
 const d={...deps,ready:ref(true),busy:ref(false),selected:ref(true),data:ref({version:2,planVersion:4,choice:'not_requested'}),pending:ref(null),confirm:ref(true),message:ref(''),planRequest:async()=>result};
 await new Function(...Object.keys(d),code.code+';return save;')(...Object.values(d))();assert.ok(d.pending.value);assert.equal(d.data.value.choice,'not_requested');assert.ok(d.message.value.includes('尚未核对一致'));
}
for(const result of [{},{...receipt,choice:'none',version:3,planVersion:4,permission:undefined},{...receipt,choice:'none',version:3,planVersion:4,savedPlanVersion:2}])assert.equal(validReminderState(result,'a'.repeat(32)),false);
console.log('PASS malformed/mismatched reminder receipt cannot clear frozen request or claim saved choice; full plan-bound state required');

{
 const backNode=ast.statements.filter(ts.isVariableStatement).flatMap(n=>[...n.declarationList.declarations]).find(n=>n.name.getText(ast)==='back');
 const backCode=(await transform('const '+backNode.getText(ast)+';',{loader:'ts'})).code;
 for(const scenario of ['stack','no-stack','redirect-failed']){const calls=[];const uni={navigateBack:options=>{calls.push('back');if(scenario!=='stack')options.fail();},redirectTo:options=>{calls.push(options.url);if(scenario==='redirect-failed')options.fail();},switchTab:options=>calls.push(options.url)};
  new Function('uni',backCode+';return back;')(uni)();assert.deepEqual(calls,scenario==='stack'?['back']:scenario==='no-stack'?['back','/pagesA/mines/v2Center?section=plans']:['back','/pagesA/mines/v2Center?section=plans','/pages/mine/mine']);
 }
 assert.match(fs.readFileSync('src/pagesA/mines/planReminder.vue','utf8'),/<V13Header[^>]*:back-action="back"/);
}
console.log('PASS actual reminder header/footer share original-task return and saved-plan fallback without writing reminder state');
