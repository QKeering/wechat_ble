import assert from 'node:assert/strict';
import fs from 'node:fs';
import ts from 'typescript';
import {transform} from 'esbuild';
const source=fs.readFileSync('src/pagesA/mines/components/V2WechatConnection.vue','utf8').split('<script setup lang="ts">')[1].split('</script>')[0];
const ast=ts.createSourceFile('wechat.ts',source,ts.ScriptTarget.Latest,true);
const names=['openNative','hide','resume','connectionStatus','clear'];
const functions=ast.statements.filter(n=>ts.isFunctionDeclaration(n)&&names.includes(n.name?.text)).map(n=>n.getText(ast)).join('\n');
const code=(await transform(functions,{loader:'ts',target:'es2022'})).code;
function setup(mode){
 const ref=value=>({value}),connection=ref({state:'configured',corpId:'ww1234567890',url:'https://work.weixin.qq.com/kfid/localqa'}),attempt=ref('none'),opening=ref(false),message=ref(''),loading=ref(false);let calls=0,callbacks;
 const uni={canIUse:()=>mode!=='unsupported',openCustomerServiceChat:body=>{calls++;callbacks=body;if(mode==='throw')throw Error('native unavailable');}};
 const d={connection,attempt,opening,message,loading,owner:()=> 'A',uni,load:async()=>{connection.value={state:'configured'};}};
 const api=new Function(...Object.keys(d),`let revision=0,verifiedOwner='A',pendingReturn=false;${code};return {${names.join(',')}};`)(...Object.values(d));
 return {d,api,calls:()=>calls,callbacks:()=>callbacks};
}
const x=setup('normal');x.api.openNative();x.api.openNative();assert.equal(x.calls(),1);assert.equal(x.d.attempt.value,'requested');assert.equal(x.callbacks().showMessageCard,false);assert.equal(x.callbacks().sendMessageTitle,undefined);
x.callbacks().success();x.callbacks().complete();assert.equal(x.d.attempt.value,'accepted');x.api.hide();x.api.resume();assert.equal(x.d.attempt.value,'returned');assert.equal(x.api.connectionStatus(),'已返回，关联未核验');x.callbacks().fail();assert.equal(x.d.attempt.value,'returned','Late native callback cannot overwrite returned state');
for(const mode of ['throw','unsupported']){const y=setup(mode);y.api.openNative();assert.equal(y.d.opening.value,false);assert.ok(y.d.message.value);if(mode==='throw')assert.equal(y.d.attempt.value,'failed');else assert.equal(y.calls(),0);}
console.log('PASS actual WeChat continuation: single-flight, accepted/returned distinction, late callback isolation, unsupported and synchronous native failure');

const loadNode=ast.statements.find(n=>ts.isFunctionDeclaration(n)&&n.name?.text==='load');
const loadCode=(await transform(loadNode.getText(ast),{loader:'ts',target:'es2022'})).code;
function loadHarness(){
 const user={token:'qa-token'},connection={value:null},loading={value:false},message={value:''},calls=[];let currentOwner='A';
 const deps={user,connection,loading,message,owner:()=>currentOwner,uni:{$uv:{http:{get:()=>new Promise((resolve,reject)=>calls.push({resolve,reject}))}}}};
 const run=new Function(...Object.keys(deps),`let revision=0,verifiedOwner='';function clear(){revision++;verifiedOwner='';connection.value=null;loading.value=false;message.value='';}${loadCode};return {load,invalidate:clear};`)(...Object.values(deps));
 return {...deps,run,calls,setOwner:v=>{currentOwner=v;}};
}
const meta={accountAssociation:'not_verified',healthSharing:false,subscription:'not_requested',delivery:'unknown'};
for(const value of [{...meta,state:'not_configured',corpId:'',url:''},{...meta,state:'configured',corpId:'ww1234567890',url:'https://work.weixin.qq.com/kfid/localqa'}]){
 const h=loadHarness(),flight=h.run.load();assert.equal(h.loading.value,true);h.calls[0].resolve(value);await flight;assert.equal(h.connection.value,value);assert.equal(h.loading.value,false);
}
for(const value of [{...meta,state:'configured',corpId:'ww1234567890',url:'https://work.weixin.qq.com/kfid/localqa',healthSharing:true},{...meta,state:'not_configured',corpId:'',url:'',delivery:'sent'},null,{}, {state:'unknown'}, {state:'configured',corpId:'bad',url:'https://work.weixin.qq.com/kfid/localqa'},{state:'configured',corpId:'ww1234567890',url:'https://untrusted.invalid/kfid/localqa'},{state:'configured',corpId:'ww1234567890',url:'https://work.weixin.qq.com/kfid/localqa?private=1'}]){
 const h=loadHarness(),flight=h.run.load();h.calls[0].resolve(value);await flight;assert.equal(h.connection.value,null);assert.ok(h.message.value);assert.equal(h.loading.value,false);
}
for(const outcome of ['success','failure']){
 const h=loadHarness(),flight=h.run.load();h.run.invalidate();h.setOwner('B');const fresh=h.run.load();h.calls[1].resolve({...meta,state:'not_configured',corpId:'',url:''});await fresh;
 if(outcome==='success')h.calls[0].resolve({state:'configured',corpId:'ww1234567890',url:'https://work.weixin.qq.com/kfid/localqa'});else h.calls[0].reject(Error('old failure'));await flight;
 assert.deepEqual(h.connection.value,{...meta,state:'not_configured',corpId:'',url:''});assert.equal(h.message.value,'');
}
const loggedOut=loadHarness();loggedOut.user.token='';await loggedOut.run.load();assert.equal(loggedOut.calls.length,0);assert.ok(loggedOut.message.value);
console.log('PASS actual WeChat configuration load: strict state/entry host, malformed values blocked, logout skips request, old account success/failure isolated');

for(const patch of [{corpId:['ww1234567890']},{url:['https://work.weixin.qq.com/kfid/localqa']},{corpId:{toString:()=> 'ww1234567890'}},{url:{toString:()=> 'https://work.weixin.qq.com/kfid/localqa'}}]){const h=loadHarness(),flight=h.run.load();h.calls[0].resolve({...meta,state:'configured',corpId:'ww1234567890',url:'https://work.weixin.qq.com/kfid/localqa',...patch});await flight;assert.equal(h.connection.value,null);assert.ok(h.message.value);}
console.log('PASS native entry rejects arrays/objects coercible to an otherwise valid account or URL');

for(const mode of ['missing','throw','unknown']){const h=setup('normal');h.d.uni.canIUse=mode==='missing'?undefined:()=>{if(mode==='throw')throw Error();return 'true';};assert.doesNotThrow(()=>h.api.openNative());assert.equal(h.calls(),0);assert.equal(h.d.opening.value,false);assert.equal(h.d.attempt.value,'none');assert.ok(h.d.message.value);}
console.log('PASS missing, throwing or nonboolean capability probes retain Mini Program alternative without native request or false attempt state');
