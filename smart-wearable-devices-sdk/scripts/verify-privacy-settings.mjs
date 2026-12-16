import assert from 'node:assert/strict';
import fs from 'node:fs';
import ts from 'typescript';
import {transform} from 'esbuild';
const source=fs.readFileSync('src/pagesA/mines/v2Center.vue','utf8').split('<script setup lang="ts">')[1].split('</script>')[0];
const ast=ts.createSourceFile('privacy.ts',source,ts.ScriptTarget.Latest,true);
const n=ast.statements.find(n=>ts.isFunctionDeclaration(n)&&n.name?.text==='managePermissions');
const helper=ast.statements.find(n=>ts.isFunctionDeclaration(n)&&n.name?.text==='confirmedPermissions').getText(ast);
const prefix='const wechatPermissionsSupported=true,devicePermissionsOpen={value:true},mediaPermissionsOpen={value:false};';
const code=prefix+(await transform(helper+'\n'+n.getText(ast),{loader:'ts',target:'es2022'})).code;
for(const scenario of ['allowed','denied','failure','switched']){
 const user={userInfo:{id:1},token:'local-test'},permission={value:{'scope.record':false}},error={value:''};
 const uni={openSetting:async()=>{if(scenario==='failure')throw Error('settings unavailable');if(scenario==='switched'){user.userInfo.id=2;user.token='other-local-test';}return {authSetting:{'scope.camera':scenario==='allowed'}};}};
 const run=new Function('user','permission','error','uni','settingsBusy','loading','serial','t',code+';return managePermissions;')(user,permission,error,uni,{value:false},{value:false},0,(key)=>key);
 await run();
 if(scenario==='failure'){assert.equal(permission.value,null);assert.ok(error.value);}
 else if(scenario==='switched'){assert.equal(permission.value,null);}
 else {assert.equal(permission.value['scope.camera'],scenario==='allowed');assert.equal(error.value,'');}
}
console.log('PASS actual privacy settings: granted/denied states, failed opening leaves current status unknown, switched-account response ignored');

{
 let finish,calls=0;const permission={value:{'scope.camera':false}},settingsBusy={value:false},loading={value:true},error={value:''},user={userInfo:{id:1},token:'qa'},uni={openSetting:()=>{calls++;return new Promise(resolve=>finish=resolve);}};
 const run=new Function('user','permission','error','uni','settingsBusy','loading','serial','t',code+';return managePermissions;')(user,permission,error,uni,settingsBusy,loading,0,(key)=>key);
 const first=run();await run();assert.equal(calls,1);assert.equal(settingsBusy.value,true);assert.equal(loading.value,false);finish({authSetting:{'scope.camera':true}});await first;assert.equal(permission.value['scope.camera'],true);assert.equal(settingsBusy.value,false);
}
console.log('PASS actual privacy settings single-flight: duplicate open blocked; permission read invalidates earlier load generation');

{
 const loadNode=ast.statements.find(n=>ts.isFunctionDeclaration(n)&&n.name?.text==='load');const loadCode=(await transform(loadNode.getText(ast),{loader:'ts'})).code;
 let oldRead;const permission={value:null},settingsBusy={value:false},loading={value:false},error={value:''},bound={value:null},section={value:'privacy'},user={userInfo:{id:1},token:'qa'},uni={getSetting:()=>new Promise(resolve=>oldRead=resolve),openSetting:async()=>({authSetting:{'scope.camera':true}})};
 const run=new Function('user','permission','error','uni','settingsBusy','loading','bound','section','getBindInfo','t','let serial=0;'+code+loadCode+';return {load,managePermissions};')(user,permission,error,uni,settingsBusy,loading,bound,section,()=>{},(key)=>key);
 const first=run.load();await run.managePermissions();oldRead({authSetting:{'scope.camera':false}});await first;assert.equal(permission.value['scope.camera'],true);assert.equal(loading.value,false);
}
console.log('PASS actual privacy request race: earlier getSetting completion cannot overwrite newer settings acknowledgement');

for(const payload of [undefined,{}, {authSetting:null},{authSetting:[]},{authSetting:{'scope.camera':'true'}},{authSetting:{'scope.record':null}}]){
 const permission={value:{'scope.camera':true}},error={value:''},settingsBusy={value:false};
 const run=new Function('user','permission','error','uni','settingsBusy','loading','serial','t',code+';return managePermissions;')({userInfo:{id:1},token:'qa'},permission,error,{openSetting:async()=>payload},settingsBusy,{value:false},0,(key)=>key);
 await run();assert.equal(permission.value,null);assert.ok(error.value);assert.equal(settingsBusy.value,false);
}
console.log('PASS malformed settings responses stay unknown, never become not-requested permissions');

{
 const node=ast.statements.find(n=>ts.isFunctionDeclaration(n)&&n.name?.text==='load');const compiled=prefix+(await transform(helper+'\n'+node.getText(ast),{loader:'ts'})).code;
 for(const payload of [{},{authSetting:[]},{authSetting:{'scope.camera':1}},{authSetting:{}}]){
  const permission={value:null},error={value:''},loading={value:false};
  const run=new Function('user','permission','error','uni','settingsBusy','loading','bound','section','getBindInfo','t','let serial=0;'+compiled+';return load;')({userInfo:{id:1},token:'qa'},permission,error,{getSetting:async()=>payload},{value:false},loading,{value:null},{value:'privacy'},()=>{},(key)=>key);
  await run();if(payload.authSetting&& !Array.isArray(payload.authSetting)&&Object.keys(payload.authSetting).length===0){assert.deepEqual(permission.value,{});assert.equal(error.value,'');}else{assert.equal(permission.value,null);assert.ok(error.value);}assert.equal(loading.value,false);
 }
}
console.log('PASS initial permission reads reject malformed payloads while preserving genuine empty permission maps');

{
 const node=ast.statements.find(n=>ts.isFunctionDeclaration(n)&&n.name?.text==='load');const compiled=prefix+(await transform(helper+'\n'+node.getText(ast),{loader:'ts'})).code;let settingReads=0;const error={value:''};
 const run=new Function('user','permission','error','uni','settingsBusy','loading','bound','section','getBindInfo','t','let serial=0;'+compiled+';return load;')({userInfo:{id:1},token:'qa'},{value:null},error,{getSetting:async()=>{settingReads++;throw Error('unsupported');}},{value:false},{value:false},{value:null},{value:'messages'},()=>{},(key)=>key);
 await run();assert.equal(settingReads,0);assert.equal(error.value,'');
}
console.log('PASS message center does not read unused system permissions or show unrelated permission errors');
const rawLoad=(await transform(helper+'\n'+ast.statements.find(n=>ts.isFunctionDeclaration(n)&&n.name?.text==='load').getText(ast),{loader:'ts'})).code;
for(const [supported,expanded,reads] of [[false,false,0],[false,true,0],[true,false,0],[true,true,1]]){
 let calls=0;const d={wechatPermissionsSupported:supported,devicePermissionsOpen:{value:expanded},mediaPermissionsOpen:{value:false},user:{userInfo:{id:1},token:''},permission:{value:null},error:{value:''},uni:{getSetting:async()=>{calls++;return {authSetting:{}};}},settingsBusy:{value:false},loading:{value:false},bound:{value:null},section:{value:'privacy'},getBindInfo:()=>{throw Error('privacy must not read binding');}};
 const load=new Function(...Object.keys(d),'t','let serial=0;'+rawLoad+';return load;')(...Object.values(d),(key)=>key);await load();assert.equal(calls,reads);assert.equal(d.loading.value,false);
 if(!supported&&expanded){assert.match(d.error.value,/当前环境不能读取/);assert.equal(d.permission.value,null);}else assert.equal(d.error.value,'');
}
{
 let calls=0;const raw=(await transform(helper+'\n'+n.getText(ast),{loader:'ts'})).code;const error={value:''};
 const d={wechatPermissionsSupported:false,settingsBusy:{value:false},error,uni:{openSetting:()=>calls++}};
 await new Function(...Object.keys(d),'t',raw+';return managePermissions;')(...Object.values(d),(key)=>key)();assert.equal(calls,0);assert.match(error.value,/微信小程序内/);
}
for(const [name,field] of [['toggleDevicePermissions','devicePermissionsOpen'],['toggleMediaPermissions','mediaPermissionsOpen']]){
 const fn=ast.statements.find(n=>ts.isFunctionDeclaration(n)&&n.name?.text===name),logic=(await transform(fn.getText(ast),{loader:'ts'})).code;let reads=0;const state={value:false};const deps={devicePermissionsOpen:{value:false},mediaPermissionsOpen:{value:false},settingsBusy:{value:false},loading:{value:true},error:{value:'old'},[field]:state,load:()=>reads++};const toggle=new Function(...Object.keys(deps),'let serial=0;'+logic+';return '+name+';')(...Object.values(deps));toggle();assert.equal(reads,1);toggle();assert.equal(reads,1);
}
console.log('PASS privacy demand and environment gate: collapsed page performs no permission reads, H5 never invokes WeChat permission APIs, expanding requests only in supported environment');
