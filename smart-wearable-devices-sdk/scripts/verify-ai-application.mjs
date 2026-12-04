import assert from 'node:assert/strict';
import fs from 'node:fs';
import ts from 'typescript';
import {transform} from 'esbuild';
const source=fs.readFileSync('src/pagesA/mines/components/V2AiService.vue','utf8').split('<script setup lang="ts">')[1].split('</script>')[0];
const ast=ts.createSourceFile('application.ts',source,ts.ScriptTarget.Latest,true);
const ref=value=>({value});
async function actual(name,d){
 const n=ast.statements.find(n=>ts.isFunctionDeclaration(n)&&n.name?.text===name);assert.ok(n);
 const code=await transform(n.getText(ast).replace('(import.meta as any).env?.VITE_API_BASE',"''"),{loader:'ts',target:'es2022'});
 return new Function(...Object.keys(d),code.code+`;return ${name};`)(...Object.values(d));
}
function setup(request){return {verified:ref(true),consent:ref(true),busy:ref(false),uncertain:ref(false),status:ref({status:-1}),pending:ref(null),invite:ref(' QA '),view:ref('intro'),message:ref(''),generation:0,request,uni:{$emit:()=>{}}};}
let calls=0,finish;
const d=setup(()=>{calls++;return new Promise(resolve=>finish=resolve);});
const submit=await actual('submit',d),load=await actual('load',d);
const flight=submit();await submit();await load();assert.equal(calls,1,'Double tap and foreground refresh must not start competing requests');
finish({status:0});await flight;assert.equal(d.status.value.status,0);assert.equal(d.busy.value,false);assert.equal(d.pending.value,null);
const timeout=setup(async()=>{calls++;throw Error('timeout');});
const retry=await actual('submit',timeout);await retry();assert.equal(timeout.uncertain.value,true);assert.deepEqual(timeout.pending.value,{inviteCode:'QA'});
const count=calls;await retry();assert.equal(calls,count,'Unknown submission cannot be repeated before status reconciliation');
timeout.request=async()=>({status:0});await (await actual('load',timeout))();assert.equal(timeout.uncertain.value,false);assert.equal(timeout.pending.value,null);assert.equal(timeout.view.value,'status');
const rejected=setup(async()=>{throw Object.assign(Error('invalid invite'),{confirmedFailure:true});});await (await actual('submit',rejected))();assert.equal(rejected.uncertain.value,false);assert.equal(rejected.pending.value,null);assert.equal(rejected.invite.value,' QA ','Confirmed rejection preserves editable input');
for(const state of [null,{status:0},{status:1},{status:99}]){const x=setup(async()=>{throw Error('must not submit');});x.status.value=state;await (await actual('submit',x))();assert.equal(x.busy.value,false);}
console.log('PASS actual Mini application: single-flight, foreground refresh, unknown-result reconciliation, rejection draft and qualification guards');
const stale=setup(async()=>{throw Error('status read failed');});stale.status.value={status:1};await (await actual('load',stale))();assert.equal(stale.verified.value,false);assert.equal(stale.status.value.status,1);assert.ok(stale.message.value);
const unknown=setup(async()=>{throw Error('must not post');});unknown.verified.value=false;await (await actual('submit',unknown))();assert.equal(unknown.pending.value,null);assert.equal(unknown.busy.value,false);
const labelNode=ast.statements.filter(ts.isVariableStatement).flatMap(n=>[...n.declarationList.declarations]).find(n=>n.name.getText(ast)==='label');
const labelCode=(await transform('const label='+labelNode.initializer.getText(ast),{loader:'ts'})).code;
const label=new Function('verified','status','computed',labelCode+';return label.value;')(stale.verified,stale.status,fn=>({get value(){return fn();}}));assert.equal(label,'本次状态尚未确认');
console.log('PASS stale approved status is not current verification; unverified application cannot submit');

const women=fs.readFileSync('src/pagesA/mines/components/V2WomenHealth.vue','utf8').split('<script setup lang="ts">')[1].split('</script>')[0];
const womenAst=ts.createSourceFile('women.ts',women,ts.ScriptTarget.Latest,true);
const refreshNode=womenAst.statements.find(n=>ts.isFunctionDeclaration(n)&&n.name?.text==='refresh');
const refreshCode=(await transform(refreshNode.getText(womenAst),{loader:'ts',target:'es2022'})).code;
for(const confirm of [false,true]){
 let reads=0;const day=ref('2026-10-01'),pending=ref('2026-10-01'),editing=ref({date:'2026-09-01'}),busy=ref(false);
 const make=new Function('d',`let generation=0;const {day,pending,editing,busy,uni,localDate,ready}=d;async function load(){d.read();generation++;ready.value=true;} ${refreshCode};return refresh;`);
 await make({day,pending,editing,busy,ready:ref(false),localDate:()=> '2026-11-05',uni:{showModal:async()=>({confirm})},read:()=>reads++})();
 assert.equal(reads,confirm?1:0);assert.equal(day.value,confirm?'2026-11-05':'2026-10-01');
}
console.log('PASS actual Mini cycle refresh: cancel preserves unsaved date, explicit discard reloads');

const removeNode=womenAst.statements.find(n=>ts.isFunctionDeclaration(n)&&n.name?.text==='remove');
const removeCode=(await transform(removeNode.getText(womenAst),{loader:'ts',target:'es2022'})).code;
function removal(request,modal){const d={ready:ref(true),busy:ref(false),mustReload:ref(false),pending:ref(''),message:ref(''),generation:0,womenHistoryRequest:request,uni:{showModal:modal},load:async()=>{}};return {d,run:new Function(...Object.keys(d),removeCode+';return remove;')(...Object.values(d))};}
const record={date:'2026-10-01',source:'user_confirmed_date',confirmedAt:'2026-10-01T00:00:00Z'};
let confirmDelete,modals=0,writes=0;
const del=removal(async()=>{writes++;},()=>{modals++;return new Promise(resolve=>confirmDelete=resolve);});
const deleting=del.run(record);await del.run(record);assert.equal(modals,1);assert.equal(del.d.busy.value,true);
confirmDelete({confirm:false});await deleting;assert.equal(writes,0);assert.equal(del.d.busy.value,false);
const failed=removal(async()=>{throw Error('unknown deletion');},async()=>({confirm:true}));await failed.run(record);assert.equal(failed.d.mustReload.value,true);assert.equal(failed.d.busy.value,false);
const legacy=removal(async()=>{throw Error('must not delete legacy');},async()=>{throw Error('must not show modal');});await legacy.run({...record,source:'existing_cycle_profile'});
console.log('PASS actual Mini cycle deletion: modal single-flight, cancellation, unknown-result edit lock and legacy source protection');

const consentNode=ast.statements.filter(ts.isVariableStatement).flatMap(n=>[...n.declarationList.declarations]).find(n=>n.name.getText(ast)==='changeConsent');assert.ok(consentNode);
const consentCode=(await transform('const changeConsent='+consentNode.initializer.getText(ast),{loader:'ts'})).code;
const choice=ref(false),change=new Function('consent',consentCode+';return changeConsent;')(choice);
change({detail:{value:['understood']}});assert.equal(choice.value,true);
change({detail:{value:[]}});assert.equal(choice.value,false);
const again=setup(async()=>({status:0}));again.status.value={status:2};await (await actual('submit',again))();assert.equal(again.status.value.status,0,'Confirmed rejected application may explicitly reapply');
console.log('PASS application checkbox and eligibility: explicit opt-in, pending/approved/unknown blocked, rejected may reapply');

const retainedCode=(await transform(fs.readFileSync('src/pagesA/mines/components/applicationDraft.ts','utf8'),{loader:'ts',format:'esm'})).code;
const {readApplicationDraft,keepApplicationDraft}=await import('data:text/javascript;base64,'+Buffer.from(retainedCode).toString('base64'));
readApplicationDraft('A');const retained={invite:'QA invite',showInvite:true,pending:{inviteCode:'QA invite'},uncertain:true,view:'intro'};keepApplicationDraft('A',retained);retained.pending.inviteCode='edited outside';assert.equal(readApplicationDraft('A').pending.inviteCode,'QA invite','Pending request snapshot is independent');
const copy=readApplicationDraft('A');copy.invite='changed';assert.equal(readApplicationDraft('A').invite,'QA invite');assert.equal(readApplicationDraft('B'),null);keepApplicationDraft('A',retained);assert.equal(readApplicationDraft('B'),null,'Late old owner cannot write current draft');
console.log('PASS application session draft: invite/frozen request retained, snapshots isolated, account switch clears and late owner cannot overwrite');

const unverifiedRemoval=removal(async()=>{throw Error('unverified date must not be deleted');},async()=>{throw Error('unverified date must not open deletion confirmation');});unverifiedRemoval.d.ready.value=false;await unverifiedRemoval.run(record);

for(const write of [false,true])for(const patch of [{},{remark:null},{remark:'QA explanation',applyTime:'2026-11-01 08:00:00',auditTime:''},{remark:{}},{applyTime:[]},{auditTime:true}]){
 const payload={status:1,...patch},deps={user:{token:'qa',userInfo:{id:4}},uni:{request:options=>options.success({statusCode:200,data:{code:200,data:payload}})}};
 const request=await actual('request',deps),result=request(write?{}:undefined);const valid=Object.values(patch).every(value=>value==null||typeof value==='string');if(valid)assert.equal((await result).status,1);else await assert.rejects(result,/明确申请状态/);
}
console.log('PASS actual application transport validates optional explanation/time text for both status and apply receipts; malformed approved response is not adopted');

for(const state of [-1,2]){
 const deps={user:{token:'qa',userInfo:{id:4}},uni:{request:options=>options.success({statusCode:200,data:{code:200,data:{status:state}}})}};
 const request=await actual('request',deps);
 assert.equal((await request()).status,state,'Status read may legitimately report no application or rejection');
 const submission=setup(request);await (await actual('submit',submission))();
 assert.equal(submission.uncertain.value,true,'Unconfirmed apply receipt must reconcile before another write');
 assert.deepEqual(submission.pending.value,{inviteCode:'QA'});
 assert.equal(submission.view.value,'intro');
 assert.equal(submission.status.value.status,-1,'Invalid apply receipt must not replace previous status');
}
console.log('PASS apply accepts only pending/approved receipts; other valid read states retain frozen request and require reconciliation');

for(const currentView of ['intro','status']){
 const routes=[],deps={getCurrentPages:()=>[{},{}],view:ref(currentView),message:ref(''),uni:{$emit:()=>{},navigateBack:options=>options.fail(),switchTab:options=>routes.push(options.url)},records:()=>routes.push('/pages/health/health')};
 deps.returnToday=await actual('returnToday',deps);
 await (await actual('back',deps))();
 assert.deepEqual(routes,[currentView==='status'?'/pages/awareness/awareness':'/pages/health/health']);
}
const failedReturn={message:ref(''),uni:{switchTab:options=>options.fail()}};
(await actual('returnToday',failedReturn))();assert.match(failedReturn.message.value,/暂未打开/);
assert.ok(source.includes('function returnToday'));
console.log('PASS application status has Today recovery; service intro retains basic-record recovery; failed Today navigation is visible');

for(const code of [500,503,undefined,'400',400,401,403,409,422]){
 const deps={user:{token:'qa',userInfo:{id:4}},uni:{request:options=>options.success({statusCode:200,data:{code,msg:'QA response'}})}};
 const request=await actual('request',deps),submission=setup(request);
 await (await actual('submit',submission))();
 const rejected=[400,401,403,409,422].includes(code);
 assert.equal(submission.uncertain.value,!rejected);
 assert.deepEqual(submission.pending.value,rejected?null:{inviteCode:'QA'});
 assert.equal(submission.invite.value,' QA ');
}
console.log('PASS service/unknown business errors retain uncertain application; only explicit rejection codes unlock editing');

for(const currentView of ['intro','status'])for(const mode of ['direct','stack','exception']){
 const routes=[],deps={getCurrentPages:()=>Array(mode==='direct'?1:2),view:ref(currentView),uni:{$emit:()=>{},navigateBack:()=>{routes.push('back');if(mode==='exception')throw Error('navigation');}},returnToday:()=>routes.push('today'),records:()=>routes.push('body')};
 await (await actual('back',deps))();const fallback=currentView==='status'?'today':'body';assert.deepEqual(routes,mode==='direct'?[fallback]:mode==='stack'?['back']:['back',fallback]);
}
console.log('PASS direct application entry avoids navigateBack reload; existing stack and thrown navigation preserve documented intro/status destination');
for(const status of [0,1]){let calls=0;const d=setup(async()=>{calls++;return {status};});d.uni={$emit:()=>{throw Error('listener unavailable');}};await (await actual('submit',d))();assert.equal(calls,1);assert.equal(d.status.value.status,status);assert.equal(d.verified.value,true);assert.equal(d.pending.value,null);assert.equal(d.uncertain.value,false);assert.equal(d.busy.value,false);assert.equal(d.view.value,'status');assert.match(d.message.value,/申请状态已确认/);await (await actual('submit',d))();assert.equal(calls,1);}
console.log('PASS confirmed application receipt survives refresh listener failure; no uncertain status or duplicate submission');
