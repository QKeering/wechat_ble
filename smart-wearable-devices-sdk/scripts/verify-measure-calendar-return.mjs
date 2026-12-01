import assert from 'node:assert/strict';
import fs from 'node:fs';
import ts from 'typescript';
import {transform} from 'esbuild';
async function actual(file,name,deps){const script=fs.readFileSync(file,'utf8').split('<script setup lang="ts">')[1].split('</script>')[0],tree=ts.createSourceFile('page.ts',script,ts.ScriptTarget.Latest,true),decl=tree.statements.filter(ts.isVariableStatement).flatMap(n=>[...n.declarationList.declarations]).find(n=>n.name.getText(tree)===name);return new Function(...Object.keys(deps),(await transform('const '+decl.getText(tree)+';',{loader:'ts'})).code+';return '+name)(...Object.values(deps));}
for(const calendar of [false,true])for(const failed of [false,true]){
 const order=[];let fail;
 const d={confirming:{value:false},isV13:{value:true},stopMeasurementFlow:()=>order.push('stop'),uni:{navigateBack:options=>{order.push('stack');fail=options.fail;},switchTab:options=>order.push(options.url)}};
 const back=await actual(calendar?'src/pagesA/mines/historyDate.vue':'src/pagesA/healths/deviceData.vue',calendar?'back':'handleBack',d);back();assert.deepEqual(order,calendar?['stack']:['stop','stack']);if(failed){fail();assert.equal(order.at(-1),'/pages/health/health');}
}
const calendar=fs.readFileSync('src/pagesA/mines/historyDate.vue','utf8');assert.ok(calendar.includes('back :back-action="back"'));
console.log('PASS actual P018/P019 return: measurement stops local flow before stack return; direct-entry failure goes to Body; calendar cancel never emits selected date');

for(const available of [false,true]){
 const effects=[],d={isStartingMeasurement:{value:false},isV13:{value:true},measurementAvailable:{value:available},openDeviceStatus:()=>effects.push('device'),measurementRequested:{value:false},measurementCancelled:{value:true},normalizeIntegerMetric:()=>null,getLatestSpo2Data:()=>null,spo2FallbackValue:null,clearRealtimeMeasurementRecords:()=>effects.push('clear'),handleMeasure:async()=>effects.push('measure')};
 const begin=await actual('src/pagesA/healths/deviceData.vue','beginMeasurement',d);await begin();assert.deepEqual(effects,available?['clear','measure']:['device']);assert.equal(d.measurementRequested.value,available);
}
console.log('PASS actual V2 measurement start guard: unconfirmed device routes to status without clearing/starting collection; eligible flow retained');
