import assert from 'node:assert/strict';
import fs from 'node:fs';
import ts from 'typescript';
import {transform} from 'esbuild';
const source=fs.readFileSync('src/pages/login/login-mobile.vue','utf8').split('<script setup>')[1].split('</script>')[0],ast=ts.createSourceFile('phone.js',source,ts.ScriptTarget.Latest,true);
const node=ast.statements.filter(ts.isVariableStatement).flatMap(n=>[...n.declarationList.declarations]).find(n=>n.name.getText(ast)==='handlePhoneLogin');
const code=(await transform('const '+node.getText(ast)+';',{loader:'js'})).code;
for(const mode of ['success','api-failed','return-failed']){
 const phone={value:'13800000000'},verification={value:'123456'},busy={value:false},posts=[],applied=[],messages=[];let release,returns=0;
 const d={live:true,isV13:{value:true},isLoggingIn:busy,sendingCode:{value:false},agreementChecked:{value:true},phone,code:verification,validatePhoneNumber:v=>/^1[3-9]\d{9}$/.test(v),showToast:v=>messages.push(v),getErrorMessage:(e,f)=>f,getWechatProfileForNickname:()=>{throw Error('must not request profile for V2');},wx:{login:()=>new Promise(resolve=>release=resolve)},phoneLogin:async body=>{posts.push(body);if(mode==='api-failed')throw Error('API offline');return {token:'synthetic-token'};},userStore:{isUploading:false,applyLoginResponse:async(payload,options)=>applied.push(options)},uni:{showToast:()=>{},switchTab:()=>{throw Error('must preserve original task');}},returnAfterLogin:async()=>{returns++;if(mode==='return-failed')throw Error('navigation unavailable');}};
 const login=new Function(...Object.keys(d),code+';return handlePhoneLogin;')(...Object.values(d));const first=login();await login();assert.equal(busy.value,true);phone.value='13900000000';verification.value='654321';release({code:'synthetic-code'});await first;
 assert.equal(posts.length,1);assert.equal(posts[0].phone,'13800000000');assert.equal(posts[0].code,'123456');assert.equal(busy.value,false);
 assert.equal(phone.value,'13900000000');assert.equal(verification.value,'654321');
 if(mode==='api-failed'){assert.equal(applied.length,0);assert.equal(returns,0);assert.match(messages.at(-1),/登录失败/);}else{assert.equal(applied.length,1);assert.equal(applied[0].resetAccountContext,true);assert.equal(returns,1);if(mode==='return-failed')assert.match(messages.at(-1),/账号已登录/);}
}
console.log('PASS actual phone login: frozen credentials, duplicate guard, account-ring reset, original-task return, failed API retains input and navigation failure does not claim authentication failed; no SMS or login requests sent');
