import assert from 'node:assert/strict';
import fs from 'node:fs';
import ts from 'typescript';
import {transform} from 'esbuild';
const prefs=(await transform(fs.readFileSync('src/appearance/preferences.ts','utf8'),{loader:'ts',format:'esm'})).code;
const {optionalNumber,durationParts}=await import('data:text/javascript;base64,'+Buffer.from(prefs).toString('base64'));
const source=fs.readFileSync('src/pages/family/family.vue','utf8').split('<script setup lang="ts">')[1].split('</script>')[0],ast=ts.createSourceFile('family.ts',source,ts.ScriptTarget.Latest,true);
const pick=ast.statements.find(n=>ts.isFunctionDeclaration(n)&&n.name?.text==='pickNumber').getText(ast);
const declaration=ast.statements.filter(n=>ts.isVariableStatement(n)).flatMap(n=>[...n.declarationList.declarations]).find(n=>n.name.getText(ast)==='summary');
const code=(await transform(pick+';const summary='+declaration.initializer.getText(ast),{loader:'ts',target:'es2022'})).code;
const run=new Function('optionalNumber','durationParts','computed','dashboard','selectedMember',code+';return summary.value;');
const summary={sleepDuration:59.7,heartRateAvg:75,spo2Avg:98,totalSteps:0,stressText:'must not become mood'},data={summary,device:{lastSyncTime:'private sync',connected:'false'}};
for(const allow of [false,true]){
 const member={status:'active',permissions:{sleep:true,vitalSigns:allow,motion:allow,deviceStatus:allow},metrics:{heartRate:99,steps:999}};
 const result=run(optionalNumber,durationParts,fn=>({get value(){return fn();}}),{value:data},{value:member});
 assert.equal(result.sleep,'1小时0分');assert.equal(result.heartRate,allow?75:null);assert.equal(result.steps,allow?0:null);assert.equal(result.connected,false);assert.equal(result.connectionText,'连接状态未确认');assert.ok(!result.emotion.includes('must not'));if(!allow)assert.equal(result.lastSync,'未共享设备状态');
}
console.log('PASS actual family summary: explicit permission masks cached values, current average fields, zero steps, rounded duration, no stress-to-mood or string-to-connected coercion');
// Execute the actual invitation handlers with local API stubs.
const handlers=ast.statements.filter(n=>ts.isVariableStatement(n)).flatMap(n=>[...n.declarationList.declarations]).filter(n=>['loadInvitePreview','confirmAcceptInvite'].includes(n.name.getText(ast))).map(n=>'const '+n.getText(ast)+';').join('\n');
const handlerCode=(await transform(handlers,{loader:'ts',target:'es2022'})).code;
let session='A',posts=0,reads=0;
const inviteCode={value:'ABCDEF'},invitePreview={value:null},inviteError={value:''},inviteLoading={value:false},inviteSubmitting={value:false};
const normalizedInviteCode={get value(){return inviteCode.value;}};
const create=new Function('deps',`const {owner,parseInviteCode,normalizedInviteCode,inviteCode,invitePreview,inviteError,inviteLoading,inviteSubmitting,getFamilyInvitePreview,acceptFamilyInvite,uni,loadPage,formatBleErrorMessage}=deps;let inviteRevision=0;${handlerCode};return {loadInvitePreview,confirmAcceptInvite};`);
const deps={owner:()=>session,parseInviteCode:v=>v,normalizedInviteCode,inviteCode,invitePreview,inviteError,inviteLoading,inviteSubmitting,getFamilyInvitePreview:async code=>{reads++;return {inviteCode:code,canAccept:true};},acceptFamilyInvite:async()=>{posts++;},uni:{showToast(){}},loadPage:async()=>{},formatBleErrorMessage:()=>''};
const handlersRun=create(deps);
await handlersRun.confirmAcceptInvite();assert.equal(reads,1);assert.equal(posts,0,'preview must not authorize automatically');
await handlersRun.confirmAcceptInvite();assert.equal(posts,1,'separate confirmation submits');
inviteCode.value='ABCDEF';invitePreview.value={inviteCode:'ABCDEF',canAccept:undefined};await handlersRun.confirmAcceptInvite();assert.equal(posts,1,'unknown acceptance state is not approval');
let resolvePreview;const late=create({...deps,getFamilyInvitePreview:()=>new Promise(resolve=>resolvePreview=resolve)});
const reading=late.loadInvitePreview('ABCDEF');session='B';resolvePreview({inviteCode:'ABCDEF',canAccept:true});await reading;assert.equal(invitePreview.value,null,'old account preview is ignored');
console.log('PASS actual invitation handlers: preview before confirmation, explicit eligibility, account-isolated late preview');
const statusDecl=ast.statements.filter(n=>ts.isVariableStatement(n)).flatMap(n=>[...n.declarationList.declarations]).find(n=>n.name.getText(ast)==='familyScopeStatus');
const statusCode=(await transform('const result='+statusDecl.initializer.getText(ast),{loader:'ts'})).code;
const statusRun=new Function('computed','pendingInvites','home','loading','loadFailed',statusCode+';return result.value;');
const computed=fn=>({get value(){return fn();}});
assert.match(statusRun(computed,{value:[]},{value:{members:[],guardians:[{id:1}]}},{value:false},{value:false}),/已分享给谁/);
assert.match(statusRun(computed,{value:[{id:1}]},{value:{}},{value:false},{value:false}),/待你确认/);
assert.match(statusRun(computed,{value:[]},{value:{members:[],guardians:[]}},{value:false},{value:false}),/没有共享/);
const readable=ast.statements.find(n=>ts.isFunctionDeclaration(n)&&n.name?.text==='readablePermission');
const permissionCode=(await transform(readable.getText(ast),{loader:'ts'})).code;
const canRead=new Function(permissionCode+';return readablePermission;')();
assert.equal(canRead({status:'pending',permissions:{sleep:true}}),false);
assert.equal(canRead({status:'paused',permissions:{sleep:true}}),false);
assert.equal(canRead({status:'active',permissions:{sleep:true}}),true);
console.log('PASS family state: pending/outgoing sharing distinguished, inactive relationship does not show health summary');

for(const mode of ['loading','failed','missing'])assert.ok(!statusRun(computed,{value:[]},{value:mode==='missing'?{}:{members:[],guardians:[]}},{value:mode==='loading'},{value:mode==='failed'}).includes('没有共享'),'Unknown relationship state must not claim no sharing');
console.log('PASS family unknown/loading/failure states do not claim confirmed absence of sharing');

assert.equal(canRead({status:'active',permissions:{unknown:true}}),false);
assert.equal(canRead({status:'active',permissions:{sleep:'true'}}),false);
const dashboardFn=ast.statements.find(n=>ts.isFunctionDeclaration(n)&&n.name?.text==='loadDashboard');
const dashboardCode=(await transform(dashboardFn.getText(ast),{loader:'ts',target:'es2022'})).code;
let apiCalls=0,finishDashboard;
const state={value:{}},failed={value:false},busy={value:false};
const load=createDashboard();
function createDashboard(){return new Function('deps',`const {owner,dashboard,dashboardFailed,dashboardLoading,readablePermission,getFamilyRelationDashboard,getFamilyDashboard,unwrap}=deps;let dashboardRevision=0;${dashboardCode};return loadDashboard;`)({owner:()=>session,dashboard:state,dashboardFailed:failed,dashboardLoading:busy,readablePermission:canRead,getFamilyRelationDashboard:()=>{apiCalls++;return new Promise(resolve=>finishDashboard=resolve)},getFamilyDashboard:async()=>{apiCalls++;return {}},unwrap:v=>v});}
for(const member of [undefined,{id:1,status:'pending',permissions:{sleep:true}},{id:1,status:'active',permissions:{sleep:false}},{id:1,status:'active',permissions:{unknown:true}}]){await load(member);assert.equal(apiCalls,0);assert.equal(busy.value,false);}
const pending=load({id:1,relationId:2,status:'active',permissions:{sleep:true}});assert.equal(apiCalls,1);assert.equal(busy.value,true);
await load({id:1,relationId:2,status:'paused',permissions:{sleep:true}});finishDashboard({summary:{private:true}});await pending;assert.deepEqual(state.value,{});assert.equal(busy.value,false);
console.log('PASS family read gate: inactive/unknown/unshared scope makes no request; revoked selection invalidates pending summary');

const inactive=run(optionalNumber,durationParts,fn=>({get value(){return fn();}}),{value:data},{value:{status:'paused',permissions:{sleep:true,vitalSigns:true,motion:true,deviceStatus:true}}});
assert.equal(inactive.sleep,'未共享');assert.equal(inactive.heartRate,null);assert.equal(inactive.steps,null);assert.equal(inactive.lastSync,'未共享设备状态');
console.log('PASS inactive relationship masks summary and header metadata despite retained permission flags');

const contractCode=(await transform(fs.readFileSync('src/pages/family/familyContract.ts','utf8'),{loader:'ts',format:'esm'})).code;const {validFamilyRows}=await import('data:text/javascript;base64,'+Buffer.from(contractCode).toString('base64'));
const pageFn=ast.statements.find(n=>ts.isFunctionDeclaration(n)&&n.name?.text==='loadPage');const pageCode=(await transform(pageFn.getText(ast),{loader:'ts',target:'es2022'})).code;
for(const [payload,invitations,ok] of [[{members:[],guardians:[]},[],true],[{},[],false],[{members:[null],guardians:[]},[],false],[{members:[{id:{nested:1}}],guardians:[]},[],false],[{members:[{id:1},{id:'1'}],guardians:[]},[],false],[{members:[{id:1,permissions:{sleep:'true'}}],guardians:[]},[],false],[{members:[],guardians:[]},{},false],[{members:[],guardians:[]},[null],false]]){const home={value:{members:[]}},loadFailed={value:false};let dashboards=0;const d={user:{token:'qa'},validFamilyRows,loading:{value:false},owner:()=> 'qa',loadFailed,getFamilyHome:async()=>payload,getFamilyInvites:async()=>invitations,unwrap:v=>v,home,pendingInvites:{value:[]},members:{value:[]},selectedId:{value:null},loadDashboard:async()=>dashboards++,uni:{stopPullDownRefresh(){}}};const load=new Function('d',`const {user,validFamilyRows,loading,owner,loadFailed,getFamilyHome,getFamilyInvites,unwrap,home,pendingInvites,members,selectedId,loadDashboard,uni}=d;let pageRevision=0;${pageCode};return loadPage;`)(d);await load();assert.equal(loadFailed.value,!ok);assert.equal(dashboards,ok?1:0);if(!ok)assert.deepEqual(home.value,{members:[]});}
console.log('PASS actual family load: explicit empty arrays accepted; malformed home/invitations cannot become empty relationships or trigger dashboard');

const revokedSummary=run(optionalNumber,durationParts,fn=>({get value(){return fn();}}),{value:{...data,member:{id:1,status:'active',permissions:{sleep:false,vitalSigns:false,motion:false,deviceStatus:false}}}},{value:{id:1,status:'active',permissions:{sleep:true,vitalSigns:true,motion:true,deviceStatus:true},metrics:{heartRate:99}}});assert.equal(revokedSummary.sleep,'未共享');assert.equal(revokedSummary.heartRate,null);assert.equal(revokedSummary.steps,null);assert.equal(revokedSummary.lastSync,'未共享设备状态');
for(const response of [{},{member:{id:2,permissions:{sleep:true}}},{member:{id:1,permissions:[]}},{member:{id:1,status:'active',permissions:{sleep:true}},summary:{sleepMinutes:60}}]){const dashboard={value:{}},dashboardFailed={value:false};const d={owner:()=> 'qa',dashboard,dashboardFailed,dashboardLoading:{value:false},readablePermission:canRead,getFamilyRelationDashboard:async()=>response,getFamilyDashboard:async()=>response,unwrap:v=>v};const load=new Function('d',`const {owner,dashboard,dashboardFailed,dashboardLoading,readablePermission,getFamilyRelationDashboard,getFamilyDashboard,unwrap}=d;let dashboardRevision=0;${dashboardCode};return loadDashboard;`)(d);await load({id:1,status:'active',permissions:{sleep:true}});const ok=response.member?.id===1&&!Array.isArray(response.member.permissions);assert.equal(dashboardFailed.value,!ok);assert.deepEqual(dashboard.value,ok?response:{});}
console.log('PASS family dashboard identity and permission narrowing: wrong member/unknown scope rejected, fresh revoked scope masks cached values');

for(const [rows,kind,ok] of [
 [[{id:1,status:'active',permissions:{sleep:true}}],'members',true],
 [[{id:'1',permissions:{sleep:false}}],'members',true],
 [[{id:{value:1}}],'members',false],
 [[{id:true}],'members',false],
 [[{id:0}],'members',false],
 [[{id:1},{id:'1'}],'members',false],
 [[{id:1,permissions:{sleep:'true'}}],'members',false],
 [[{id:1,permissions:[]}],'members',false],
 [[{id:1,relationId:{id:2}}],'members',false],
 [[{memberId:1,guardianUserId:2,status:'active',permissions:{sleep:true}}],'guardians',true],
 [[{memberId:1,guardianUserId:null}],'guardians',false],
 [[{id:1,status:0,direction:'received',isReceived:true,isSent:false}],'invites',true],
 [[{id:1,status:['pending'],isReceived:true}],'invites',false],
 [[{id:1,status:'pending',direction:'sent',isReceived:true}],'invites',false],
 [[{id:1,status:0,isReceived:'true'}],'invites',false],
 [[{id:1,status:0,direction:'received',isReceived:false}],'invites',false],
 [[{id:1,status:0},{id:1,status:0}],'invites',false],
 [[], 'members',true], [[], 'guardians',true], [[], 'invites',true]
])assert.equal(validFamilyRows(rows,kind),ok,JSON.stringify({rows,kind}));
console.log('PASS family raw lists: valid backend IDs/scopes, explicit empty state; duplicate/coerced IDs, malformed permissions and contradictory invitation direction rejected');

{
 let stopped=false;const d={user:{token:''},loadFailed:{value:true},uni:{stopPullDownRefresh:()=>stopped=true}};
 await new Function(...Object.keys(d),pageCode+';return loadPage;')(...Object.values(d))();assert.equal(d.loadFailed.value,false);assert.equal(stopped,true);
}
console.log('PASS logged-out family entry stops before relationship requests and does not claim network failure');

for(const [minutes,steps,expectedSleep,expectedSteps] of [[1441,1.5,'--',null],[1440,0,'24小时0分',0],[-1,-1,'--',null],[60,123,'1小时0分',123]]){
 const result=run(optionalNumber,durationParts,fn=>({get value(){return fn();}}),{value:{summary:{sleepDuration:minutes,totalSteps:steps}}},{value:{status:'active',permissions:{sleep:true,motion:true}}});
 assert.equal(result.sleep,expectedSleep);assert.equal(result.steps,expectedSteps);
}
console.log('PASS actual family summary daily bounds: overday sleep and fractional/negative steps withheld; true zero retained without changing sharing masks');
