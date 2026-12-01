import assert from 'node:assert/strict';
import fs from 'node:fs';
import ts from 'typescript';
import {transform} from 'esbuild';
const source=fs.readFileSync('src/pagesA/mines/device.vue','utf8').split('<script setup lang="ts">')[1].split('</script>')[0],ast=ts.createSourceFile('device.ts',source,ts.ScriptTarget.Latest,true);
const declaration=ast.statements.filter(ts.isVariableStatement).flatMap(n=>[...n.declarationList.declarations]).find(n=>n.name.getText(ast)==='loadBoundInfo');
const code=(await transform('const '+declaration.getText(ast)+';',{loader:'ts'})).code;
for(const mode of ['current','switched','unloaded','superseded','stale-error']){
 const userStore={token:'qa',userInfo:{id:4}},boundInfo={value:{id:'prior'}},pending=[],events=[];let cleared=0;
 const deps={userStore,boundInfo,ring:{isConnected:{value:false}},ringStore:{},devicePageOwner:()=>JSON.stringify([userStore.token,userStore.userInfo.id]),getBindInfo:()=>new Promise((resolve,reject)=>pending.push({resolve,reject})),normalizeBoundInfoCommunicationDevice:x=>x,appendDeviceDiagnosticLog:event=>events.push(event),hasBoundRingIdentity:x=>!!x?.id,summarizeDevice:x=>x,clearFrontendRingBindingState:async()=>cleared++,formatBleErrorMessage:()=> 'read failed',getDevicePageSnapshot:()=>({})};
 const view=new Function(...Object.keys(deps),'let boundReadEpoch=0,devicePageActive=true;'+code+';return {load:loadBoundInfo,close:()=>{devicePageActive=false;boundReadEpoch++;}};')(...Object.values(deps));
 const first=view.load();
 if(mode==='switched'){userStore.token='other';userStore.userInfo.id=6;}
 if(mode==='unloaded')view.close();
 if(mode==='superseded'){const newer=view.load();pending[1].resolve({id:'new'});await newer;}
 if(mode==='stale-error'){userStore.token='other';pending[0].reject(Error('offline'));}else pending[0].resolve(mode==='current'?null:{id:'old'});
 await first;
 assert.equal(cleared,mode==='current'?1:0);assert.deepEqual(boundInfo.value,mode==='current'?null:mode==='superseded'?{id:'new'}:{id:'prior'});assert.equal(events.length,['current','superseded'].includes(mode)?1:0);
}
const node=ast.statements.find(n=>ts.isExpressionStatement(n)&&n.getText(ast).startsWith('watch(devicePageOwner,'));const watchCode=(await transform(node.getText(ast),{loader:'ts'})).code;
let handler,loads=0;const boundInfo={value:{id:'old'}},singleReadResults={value:{firmware:'old'}};new Function('watch','devicePageOwner','boundInfo','singleReadResults','loadBoundInfo',"let boundReadEpoch=0,deviceRefreshEpoch=0,refreshDeviceInfoPromise=null;const busyText={value:''},lastActionText={value:''};"+watchCode)((owner,callback)=>handler=callback,()=> 'qa',boundInfo,singleReadResults,()=>loads++);handler();assert.equal(boundInfo.value,null);assert.deepEqual(singleReadResults.value,{});assert.equal(loads,1);
console.log('PASS actual P065 binding reads: account/unload/newer-read boundaries, stale errors ignored, current empty binding only may clear, account change resets page snapshots');
