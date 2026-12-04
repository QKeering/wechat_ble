import assert from 'node:assert/strict';
import fs from 'node:fs';
import ts from 'typescript';
import {transform} from 'esbuild';
const source=fs.readFileSync('src/pagesA/mines/onlineFeedback.vue','utf8').split('<script setup lang="ts">')[1].split('</script>')[0];
const ast=ts.createSourceFile('feedback.ts',source,ts.ScriptTarget.Latest,true);
const statement=ast.statements.find(n=>ts.isExpressionStatement(n)&&n.getText(ast).startsWith('watch(()=>JSON.stringify'));
const refs=Object.fromEntries(['feedbackPreview','submitted','submitResult','category','devicePreview','description','contact','imagePaths','includeDevice','previewError','submitUncertain','previewSubmitReady','previewing','submitting'].map(key=>[key,{value:'OLD'}]));
const code=(await transform(statement.getText(ast),{loader:'ts'})).code;
new Function('watch','account',...Object.keys(refs),code)((source,callback)=>callback(),{userInfo:{id:2},token:'new'},...Object.values(refs));
assert.equal(refs.submitted.value,false);assert.deepEqual(refs.submitResult.value,{});assert.equal(refs.category.value,'');assert.deepEqual(refs.devicePreview.value,{name:'-',mac:'-',version:'-'});assert.equal(refs.description.value,'');assert.equal(refs.feedbackPreview.value,null);
const declaration=ast.statements.filter(ts.isVariableStatement).flatMap(n=>[...n.declarationList.declarations]).find(n=>n.name.getText(ast)==='collectFeedbackContext');
const collector=(await transform('const '+declaration.getText(ast)+';',{loader:'ts'})).code;
let resolve;const account={userInfo:{id:1},token:'A'},devicePreview={value:{name:'current'}},uni={getStorageSync:()=>({}),getSystemInfoSync:()=>({})};
const collect=new Function('account','useUserStore','uni','getBoundRingDevice','getFirstText','devicePreview','sourcePage','sourceFaqId','sourceFaqTitle',collector+';return collectFeedbackContext;')(account,()=>account,uni,()=>new Promise(r=>resolve=r),(s,keys)=>keys.map(k=>s[k]).find(v=>v!=null)||'',devicePreview,{value:''},{value:''},{value:''});
const flight=collect();account.userInfo={id:2};account.token='B';resolve({deviceName:'old account device'});await flight;assert.deepEqual(devicePreview.value,{name:'current'});
console.log('PASS actual feedback account switch clears old receipt/form/device; stale device lookup cannot overwrite current account preview');

async function actualHandler(name,deps){const node=ast.statements.filter(ts.isVariableStatement).flatMap(n=>[...n.declarationList.declarations]).find(n=>n.name.getText(ast)===name);const compiled=(await transform('const fn='+node.initializer.getText(ast),{loader:'ts'})).code;return new Function(...Object.keys(deps),compiled+';return fn;')(...Object.values(deps));}
{
 let callback;const account={userInfo:{id:1},token:'A'},imagePaths={value:[]};
 const choose=await actualHandler('chooseImages',{account,imagePaths,canAddImage:{value:true},MAX_IMAGE_COUNT:3,MAX_IMAGE_SIZE:500,uni:{chooseImage:r=>callback=r.success,showToast:()=>{}}});
 choose();account.userInfo.id=2;callback({tempFiles:[{path:'old-private-image',size:100}]});assert.deepEqual(imagePaths.value,[]);
}
{
 let reject;const account={userInfo:{id:1},token:'A'},previewing={value:false},submitting={value:false},previewError={value:''};
 const d={account,previewing,submitting,previewError,previewSubmitReady:{value:false},validateForm:()=>true,includeDevice:{value:false},collectFeedbackContext:()=>{},feedbackPreview:{value:null},imagePaths:{value:[]},category:{value:'other'},selectedCategoryLabel:{value:'其他'},description:{value:'QA synthetic feedback description'},contact:{value:''},sourcePage:{value:'qa'},sourceFaqId:{value:''},sourceFaqTitle:{value:''},uni:{hideKeyboard:()=>{},pageScrollTo:()=>{}},getFeedbackSubmissionCapability:()=>new Promise((_,r)=>reject=r),formatBleErrorMessage:()=> 'OLD ERROR'};
 const prepare=await actualHandler('prepareFeedbackPreview',d);const flight=prepare();account.userInfo.id=2;previewError.value='new account state';previewing.value=true;reject(Error('old request'));await flight;assert.equal(previewError.value,'new account state');assert.equal(previewing.value,true,'Old completion must not release a newer account preview lock');
}
{
 let reject;const account={userInfo:{id:1},token:'A'},submitting={value:false},previewError={value:''},submitted={value:false};
 const snapshot={owner:'1',token:'A',paths:[],uploaded:[],payload:{operationKey:'qa'}};
 const confirm=await actualHandler('confirmPreview',{account,submitting,previewError,submitted,feedbackPreview:{value:snapshot},previewSubmitReady:{value:true},submitResult:{value:{}},submitUncertain:{value:false},uploadFeedbackImage:()=>{},submitFeedbackSnapshot:()=>new Promise((_,r)=>reject=r),formatBleErrorMessage:()=> 'OLD ERROR'});
 const flight=confirm();account.userInfo.id=2;submitting.value=true;previewError.value='new account state';reject(Error('old submit'));await flight;assert.equal(submitted.value,false);assert.equal(previewError.value,'new account state');assert.equal(submitting.value,true);
}
console.log('PASS actual late image picker, preview rejection and submission completion cannot contaminate new-account images/errors/locks; no uploads or feedback sent');

for(const feedbackId of [undefined,null,false,true,0,12,{},[],['FB-QA'],'','   ','x'.repeat(129),'FB-QA-ONLY']){
 const snapshot={owner:'1',token:'A',paths:[],uploaded:[],payload:{operationKey:'qa-preserved'}},feedbackPreview={value:snapshot},submitted={value:false},submitResult={value:{}},submitting={value:false},previewError={value:''},submitUncertain={value:false};let sent;
 const confirm=await actualHandler('confirmPreview',{account:{userInfo:{id:1},token:'A'},submitting,previewError,submitted,feedbackPreview,previewSubmitReady:{value:true},submitResult,submitUncertain,uploadFeedbackImage:()=>{throw Error('unexpected upload');},submitFeedbackSnapshot:async payload=>{sent=payload;return {feedbackId};},formatBleErrorMessage:e=>e.message});
 await confirm();const valid=feedbackId==='FB-QA-ONLY';assert.equal(submitted.value,valid);assert.equal(submitting.value,false);assert.equal(feedbackPreview.value,snapshot);assert.equal(sent.operationKey,'qa-preserved');
 if(valid){assert.equal(submitResult.value.feedbackId,feedbackId);assert.equal(submitUncertain.value,false);}else{assert.deepEqual(submitResult.value,{});assert.match(previewError.value,/反馈编号/);assert.equal(submitUncertain.value,true);}
}
console.log('PASS actual feedback success requires backend string receipt; malformed IDs retain frozen preview and operation key for result verification retry');
