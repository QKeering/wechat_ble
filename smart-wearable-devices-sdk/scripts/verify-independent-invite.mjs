import assert from 'node:assert/strict';import fs from 'node:fs';import ts from 'typescript';import {transform} from 'esbuild';
const source=fs.readFileSync('src/pages/family/acceptInvite.vue','utf8').split('<script setup lang="ts">')[1].split('</script>')[0],ast=ts.createSourceFile('invite.ts',source,ts.ScriptTarget.Latest,true);
const decl=name=>ast.statements.filter(ts.isVariableStatement).flatMap(n=>[...n.declarationList.declarations]).find(n=>n.name.getText(ast)===name).getText(ast);
const functions=['returnToFamily','loadPreview','confirmAccept'].map(name=>ast.statements.find(n=>ts.isFunctionDeclaration(n)&&n.name?.text===name).getText(ast)).join('\n');
const code=(await transform('const '+decl('normalizedCode')+';const '+decl('acceptDisabled')+';'+functions,{loader:'ts'})).code;
const ref=value=>({value});
function setup(overrides={}){const calls=[],timers=[],d={user:{token:'qa'},owner:()=>d.user.token,inviteCode:ref('ABCDEF'),preview:ref(null),loading:ref(false),submitting:ref(false),accepted:ref(false),errorText:ref(''),computed:fn=>({get value(){return fn();}}),getFamilyInvitePreview:async()=>({inviteCode:'ABCDEF',canAccept:true,inviterName:'QA',permissionSummary:'QA scope',expireTime:'QA time'}),acceptFamilyInvite:async code=>calls.push(code),uni:{showToast:o=>calls.push(o.title),redirectTo:o=>calls.push(o.url)},formatBleErrorMessage:()=> 'failed',setTimeout:fn=>timers.push(fn)};Object.assign(d,overrides);const api=new Function('d',`const {${Object.keys(d).join(',')}}=d;let revision=0,active=true;${code};return {loadPreview,confirmAccept,leave(){active=false;revision++;}};`)(d);return {d,api,calls,timers};}
const logged=setup();logged.d.user.token='';await logged.api.loadPreview();assert.match(logged.d.errorText.value,/登录/);assert.equal(logged.d.preview.value,null);
for(const patch of [{canAccept:undefined},{inviteCode:'OTHER'},{permissionSummary:{}},{canAccept:'true'}]){
 const h=setup({getFamilyInvitePreview:async()=>({inviteCode:'ABCDEF',canAccept:true,inviterName:'QA',permissionSummary:'QA scope',expireTime:'QA time',...patch})});await h.api.loadPreview();assert.equal(h.d.preview.value,null);await h.api.confirmAccept();assert.deepEqual(h.calls,[]);
}
const h=setup();await h.api.loadPreview();await h.api.confirmAccept();assert.deepEqual(h.calls,['ABCDEF','已接受邀请']);h.api.leave();h.timers[0]();assert.equal(h.calls.length,2,'Late navigation after unload must be ignored');
const switched=setup();await switched.api.loadPreview();switched.d.user.token='';await switched.api.confirmAccept();assert.deepEqual(switched.calls,[]);
const changed=setup();await changed.api.loadPreview();changed.d.inviteCode.value='OTHER';await changed.api.confirmAccept();assert.deepEqual(changed.calls,[]);
console.log('PASS independent invite: login required, exact preview/code and explicit eligibility, changed account/code blocked, post-unload navigation suppressed');

for(const mutation of ['account','code','unload']){
 let finish;const h=setup({getFamilyInvitePreview:()=>new Promise(resolve=>finish=resolve)}),flight=h.api.loadPreview();
 if(mutation==='account')h.d.user.token='other';else if(mutation==='code')h.d.inviteCode.value='OTHER';else h.api.leave();
 finish({inviteCode:'ABCDEF',canAccept:true,inviterName:'QA',permissionSummary:'QA scope',expireTime:'QA time'});await flight;assert.equal(h.d.preview.value,null);
}
console.log('PASS late invite preview is ignored after account/code change or unload');

const once=setup();await once.api.loadPreview();await once.api.confirmAccept();await once.api.confirmAccept();await once.api.loadPreview();assert.equal(once.calls.filter(x=>x==='ABCDEF').length,1);assert.equal(once.d.accepted.value,true);assert.equal(once.d.submitting.value,false);assert.ok(once.d.preview.value);console.log('PASS accepted invitation stays locked during delayed return; repeat accept/preview cannot resubmit');
