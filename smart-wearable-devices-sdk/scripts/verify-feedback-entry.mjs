import assert from 'node:assert/strict';
import fs from 'node:fs';
import ts from 'typescript';
import {transform} from 'esbuild';
const source=fs.readFileSync('src/pagesA/mines/onlineFeedback.vue','utf8').split('<script setup lang="ts">')[1].split('</script>')[0],ast=ts.createSourceFile('feedback.ts',source,ts.ScriptTarget.Latest,true);
const decl=ast.statements.filter(ts.isVariableStatement).flatMap(n=>[...n.declarationList.declarations]).find(n=>n.name.getText(ast)==='feedbackQueryText');
const load=ast.statements.find(n=>ts.isExpressionStatement(n)&&n.getText(ast).startsWith('onLoad('));
const unload=ast.statements.find(n=>ts.isExpressionStatement(n)&&n.getText(ast).startsWith('onUnload('));
const code=(await transform('const '+decl.getText(ast)+';let feedbackPageActive=true;'+load.getText(ast)+unload.getText(ast),{loader:'ts',target:'es2022'})).code;
for(const [title,expected] of [['剩余10%电量','剩余10%电量'],['%E5%90%8C%E6%AD%A5','同步'],['bad%ZZ','bad%ZZ'],[{},''],['🙂'.repeat(161),'🙂'.repeat(160)]]){
 let onLoad,onUnload,prefill,reads=0;const refs={sourcePage:{value:''},sourceFaqId:{value:''},sourceFaqTitle:{value:''},description:{value:''},category:{value:''},submitResult:{value:{}}};
 const deps={...refs,uni:{onKeyboardHeightChange:()=>{},offKeyboardHeightChange:()=>{}},handleKeyboardHeightChange:()=>{},feedbackInstance:{getOpenerEventChannel:()=>({on:(name,fn)=>prefill=fn})},usesPreviewFlow:{value:true},prepareFeedbackPreview:()=>{},account:{userInfo:{id:1},token:'test-only'},getCustomerServiceConfig:async()=>({}),collectFeedbackContext:async()=>reads++};
 new Function('onLoad','onUnload',...Object.keys(deps),code)(fn=>onLoad=fn,fn=>onUnload=fn,...Object.values(deps));
 await onLoad({source:'v2_help',faqId:'faq',faqTitle:title});assert.equal(refs.sourceFaqTitle.value,expected);assert.equal(refs.sourcePage.value,'v2_help');assert.equal(reads,1);
 onUnload();prefill({description:'must not fill a closed feedback page'});assert.equal(refs.description.value,'');
}
{
 let onLoad,onUnload,resolve,reads=0;const result={value:{}};
 const deps={sourcePage:{value:''},sourceFaqId:{value:''},sourceFaqTitle:{value:''},description:{value:''},category:{value:''},submitResult:result,uni:{onKeyboardHeightChange:()=>{},offKeyboardHeightChange:()=>{}},handleKeyboardHeightChange:()=>{},feedbackInstance:null,usesPreviewFlow:{value:true},prepareFeedbackPreview:()=>{},account:{userInfo:{id:1},token:'test-only'},getCustomerServiceConfig:()=>new Promise(r=>resolve=r),collectFeedbackContext:()=>reads++};
 new Function('onLoad','onUnload',...Object.keys(deps),code)(fn=>onLoad=fn,fn=>onUnload=fn,...Object.values(deps));
 const flight=onLoad({source:'v2_help'});onUnload();resolve({customerServiceWechat:'old-config'});await flight;assert.deepEqual(result.value,{});assert.equal(reads,0);
}
console.log('PASS actual feedback initialization: percent/encoded/malformed title, Unicode length bound, closed-page prefill and late configuration ignored; no feedback sent');
