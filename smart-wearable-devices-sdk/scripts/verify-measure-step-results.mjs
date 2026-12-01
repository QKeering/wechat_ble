import assert from 'node:assert/strict';import fs from 'node:fs';import ts from 'typescript';import {transform} from 'esbuild';
const source=fs.readFileSync('src/pagesA/healths/deviceData.vue','utf8').split('<script setup lang="ts">')[1].split('</script>')[0],ast=ts.createSourceFile('measure.ts',source,ts.ScriptTarget.Latest,true);
const nodes=ast.statements.filter(n=>ts.isFunctionDeclaration(n)&&n.name?.text==='getMeasureStepDesc'||ts.isVariableStatement(n)&&n.declarationList.declarations.some(d=>['getMeasureStepDesc','measureStepItems','measureStepOrder'].includes(d.name.getText(ast))));
const code=(await transform(nodes.map(n=>n.getText(ast)).join('\n'),{loader:'ts'})).code;
for(const v13 of [true,false])for(const missing of [true,false])for(const unsupported of [true,false]){
 const ref=value=>({value});const d={computed:fn=>({get value(){return fn()}}),isV13:ref(v13),measureStatus:ref('completed'),wearCheckStatus:ref('worn'),heartRate:ref(missing?null:65),heartRateVariability:ref(missing?null:40),spo2Value:ref(missing?null:98),temperature:ref(missing?null:36.4),formatTemperatureMetric:String,isTemperatureUnsupportedDevice:()=>unsupported};
 const result=new Function(...Object.keys(d),code+';return measureStepItems;')(...Object.values(d));
 assert.equal(result.value.length,unsupported?3:4);
 for(const item of result.value){assert.equal(item.done,!v13||!missing);if(missing)assert.equal(item.desc,v13?'本轮未返回':'等待数据');else assert.notEqual(item.desc,'本轮未返回');}
}
console.log('PASS actual measurement steps: V13 missing values never marked done; completed missing values explicit, returned metrics and unsupported temperature preserved; classic unchanged');
