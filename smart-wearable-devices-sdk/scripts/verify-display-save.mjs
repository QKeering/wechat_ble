import assert from 'node:assert/strict';
import fs from 'node:fs';
import ts from 'typescript';
import {transform} from 'esbuild';
const source=fs.readFileSync('src/pagesA/mines/display.vue','utf8').split('<script setup lang="ts">')[1].split('</script>')[0];
const ast=ts.createSourceFile('display.ts',source,ts.ScriptTarget.Latest,true);
const fn=ast.statements.find(n=>ts.isFunctionDeclaration(n)&&n.name?.text==='save');
const code=(await transform(fn.getText(ast),{loader:'ts',target:'es2022'})).code;
for(const failure of [false,true]){
 const d={dirty:{value:true},saving:{value:false},message:{value:''},selectedScale:{value:1.5},selectedMotion:{value:true},saveDisplay:(scale,motion)=>{assert.equal(scale,1.5);assert.equal(motion,true);if(failure)throw Error('storage unavailable');}};
 const save=new Function(...Object.keys(d),code+';return save;')(...Object.values(d));save();
 assert.equal(d.saving.value,false);assert.equal(d.selectedScale.value,1.5);assert.equal(d.selectedMotion.value,true);assert.ok(d.message.value.includes(failure?'未确认':'已保存'));
}
console.log('PASS actual display save: explicit values, confirmed success, failed persistence retains selection and releases lock');

const change=ast.statements.filter(ts.isVariableStatement).flatMap(n=>[...n.declarationList.declarations]).find(n=>n.name.getText(ast)==='changeMotion');
const changeCode=(await transform('const changeMotion='+change.initializer.getText(ast),{loader:'ts'})).code;
const selectedMotion={value:false},message={value:'previous'};const choose=new Function('dirty','selectedMotion','message',changeCode+';return changeMotion;')({value:false},selectedMotion,message);
choose({detail:{value:['reduced']}});assert.equal(selectedMotion.value,true);assert.equal(message.value,'');choose({detail:{value:[]}});assert.equal(selectedMotion.value,false);
console.log('PASS explicit reduced-motion checkbox updates preview, without persisting automatically');

{
 const declaration=ast.statements.filter(ts.isVariableStatement).flatMap(n=>[...n.declarationList.declarations]).find(n=>n.name.getText(ast)==='preview');const logic=(await transform('const '+declaration.getText(ast)+';',{loader:'ts'})).code;
 for(const scale of [1,1.25,1.5]){const preview=new Function('computed','selectedScale','selectedMotion',logic+';return preview;')(fn=>({get value(){return fn();}}),{value:scale},{value:false});assert.ok(preview.value.includes(`--v2-header-size:${42*scale}rpx`));assert.ok(preview.value.includes(`--v2-text-scale:${scale};`));}
}
console.log('PASS actual display preview includes navigation title and scale tokens at100/125/150 percent');

const retryNode=ast.statements.find(n=>ts.isFunctionDeclaration(n)&&n.name?.text==='retryRead');const retryCode=(await transform(retryNode.getText(ast),{loader:'ts'})).code;
for(const dirty of [false,true])for(const failed of [false,true]){
 const d={saving:{value:false},dirty:{value:dirty},selectedScale:{value:1.25},selectedMotion:{value:false},scale:{value:1.5},reducedMotion:{value:true},readError:{value:failed?'read failed':''},message:{value:''},readDisplay:()=>{}};
 new Function(...Object.keys(d),retryCode+';return retryRead;')(...Object.values(d))();
 assert.equal(d.selectedScale.value,dirty||failed?1.25:1.5);assert.equal(d.selectedMotion.value,!(dirty||failed));assert.ok(d.message.value.includes(failed?'仍未读取':dirty?'未保存':'恢复预览'));
}
console.log('PASS actual display retry: clean preview adopts saved preference; dirty preview or failed reread retains user selection');
