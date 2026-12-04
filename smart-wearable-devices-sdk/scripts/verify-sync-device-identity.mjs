import assert from 'node:assert/strict';
import fs from 'node:fs';
import ts from 'typescript';
import {transform} from 'esbuild';
const binding=(await transform(fs.readFileSync('src/utils/ringBinding.ts','utf8').replace(/^import .*;\s*$/gm,''),{loader:'ts',format:'esm'})).code;
const {getBoundRingIdentity}=await import('data:text/javascript;base64,'+Buffer.from(binding).toString('base64'));
const statusCode=(await transform(fs.readFileSync('src/pagesA/mines/components/syncStatus.ts','utf8'),{loader:'ts',format:'esm'})).code;
const {syncStatus}=await import('data:text/javascript;base64,'+Buffer.from(statusCode).toString('base64'));
const script=fs.readFileSync('src/pagesA/mines/components/V2SyncStatus.vue','utf8').split('<script setup lang="ts">')[1].split('</script>')[0],ast=ts.createSourceFile('sync.ts',script,ts.ScriptTarget.Latest,true);
const decl=name=>ast.statements.filter(ts.isVariableStatement).flatMap(n=>[...n.declarationList.declarations]).find(n=>n.name.getText(ast)===name);
const code=(await transform('const '+decl('normal').getText(ast)+';const '+decl('state').getText(ast)+';',{loader:'ts'})).code;
const run=(bound,current,loading=false)=>new Function('computed','getBoundRingIdentity','syncStatus','props','ring',code+';return state.value;')(fn=>({get value(){return fn();}}),getBoundRingIdentity,syncStatus,{bound,loading},{deviceInfo:current,isConnected:true,latestMetrics:{historyStatus:'completed'},uploadingStatus:'success'});
for(const invalid of [{mac:{}},{mac:['B0:06:02:25:11:D9']},{mac:true},{mac:123},{mac:'unknown'},{mac:'[object Object]'},{mac:'aa'},{uniMacId:'ios-uuid-only'}]){
 const state=run(invalid,invalid);assert.equal(state.connection,'尚未核对当前设备');assert.equal(state.uploading,'尚未确认');assert.equal(state.reading,'尚未确认');
}
for(const value of [{mac:'B0:06:02:25:11:D9'},{device_mac:'b006022511d9'},{mac:'b0-06-02-25-11-d9'},{advertis:{macInfo:'B0:06:02:25:11:D9'}},{uniMacId:'B0:06:02:25:11:D9'}]){
 const state=run(value,{mac:'b006022511d9'});assert.equal(state.connection,'已连接');assert.equal(state.reading,'本机读取已结束');assert.match(state.uploading,/云端处理待核对/);
}
assert.equal(run({mac:'B0:06:02:25:11:D9'},{mac:'B0:06:02:25:11:DA'}).uploading,'尚未确认');
assert.equal(run({mac:'B0:06:02:25:11:D9'},{mac:'B0:06:02:25:11:D9'},true).connection,'尚未核对当前设备');
assert.equal(getBoundRingIdentity({mac:{toString:()=> 'B0:06:02:25:11:D9'}}),'');
console.log('PASS actual sync identity gate: malformed/coerced identities cannot expose stages; full MAC formats/advertising/iOS MAC match, other device/loading remain unknown');
