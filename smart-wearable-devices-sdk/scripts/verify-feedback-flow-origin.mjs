import assert from 'node:assert/strict';
import fs from 'node:fs';
import ts from 'typescript';
import {transform} from 'esbuild';
const source=fs.readFileSync('src/pagesA/mines/onlineFeedback.vue','utf8').split('<script setup lang="ts">')[1].split('</script>')[0],ast=ts.createSourceFile('feedback.ts',source,ts.ScriptTarget.Latest,true);
const decl=name=>ast.statements.filter(ts.isVariableStatement).flatMap(n=>[...n.declarationList.declarations]).find(n=>n.name.getText(ast)===name);
const modeCode=(await transform('const '+decl('usesPreviewFlow').getText(ast)+';',{loader:'ts'})).code,submitCode=(await transform('const '+decl('handleSubmit').getText(ast)+';',{loader:'ts'})).code;
for(const [appearance,origin,expected] of [[false,'v2_help',true],[true,'v2_help',true],[true,'mine_menu',true],[false,'mine_menu',false]]){
 const usesPreviewFlow=new Function('isV13','sourcePage','computed',modeCode+';return usesPreviewFlow;')({value:appearance},{value:origin},fn=>({get value(){return fn();}}));assert.equal(usesPreviewFlow.value,expected);
 let previews=0;const d={usesPreviewFlow,prepareFeedbackPreview:async()=>previews++,submitting:{value:false},validateForm:()=>false};await new Function(...Object.keys(d),submitCode+';return handleSubmit;')(...Object.values(d))();assert.equal(previews,expected?1:0);
}
console.log('PASS actual feedback flow selector and submit handler: explicit V2 help source retains preview across appearance modes; no direct send');
