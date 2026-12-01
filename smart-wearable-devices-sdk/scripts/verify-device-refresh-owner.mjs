import assert from 'node:assert/strict';
import fs from 'node:fs';
import ts from 'typescript';
import {transform} from 'esbuild';
const source=fs.readFileSync('src/pagesA/mines/device.vue','utf8').split('<script setup lang="ts">')[1].split('</script>')[0],ast=ts.createSourceFile('device.ts',source,ts.ScriptTarget.Latest,true);
const decl=name=>ast.statements.filter(ts.isVariableStatement).flatMap(n=>[...n.declarationList.declarations]).find(n=>n.name.getText(ast)===name);
const code=(await transform('const '+decl('runDeviceInfoRefresh').getText(ast)+';',{loader:'ts'})).code;
for(const mode of ['current','switch-restore','switch-read','switch-wait','device-read','device-wait','stale-error']){
 let owner='A',persisted=0,loaded=0,toasts=0,read=0;const busyText={value:''},lastActionText={value:''},ring={deviceInfo:{value:{id:'ring-A'}}};
 const deps={isBusy:{value:false},devicePageOwner:()=>owner,ring,boundInfo:{value:null},getBoundRingIdentity:d=>d?.id||'',getLegacyBleHistoryExclusiveSnapshot:()=>({active:false}),busyText,lastActionText,appendDeviceDiagnosticLog:()=>{},getDevicePageSnapshot:()=>({}),ensureDeviceReady:async()=>{if(mode==='switch-restore')owner='B';return true;},controller:{refreshDeviceInfoData:async()=>{read++;if(mode==='switch-read'||mode==='stale-error')owner='B';if(mode==='device-read')ring.deviceInfo.value={id:'ring-B'};if(mode==='stale-error')throw Error('old');return {failed:[]};},lastRefreshResult:{value:null}},waitForDeviceInfoSnapshot:async()=>{if(mode==='switch-wait')owner='B';if(mode==='device-wait')ring.deviceInfo.value={id:'ring-B'};},DEVICE_INFO_SNAPSHOT_WAIT_MS:2000,persistDeviceIdentityCacheFromRefresh:()=>persisted++,batteryValue:{value:50},firmwareText:{value:'QA'},formatBleErrorMessage:()=> 'error',uni:{showToast:()=>toasts++},loadBoundInfo:async()=>loaded++};
 const run=new Function(...Object.keys(deps),'let deviceRefreshEpoch=0,devicePageActive=true;'+code+';return runDeviceInfoRefresh;')(...Object.values(deps));await run();assert.equal(persisted,mode==='current'?1:0);assert.equal(toasts,0);assert.equal(read,mode==='switch-restore'?0:1);assert.equal(loaded,['current','device-read','device-wait'].includes(mode)?1:0);assert.equal(lastActionText.value,mode==='current'?'电量/版本已更新':'');
}
const wrapper=(await transform('const '+decl('refreshDeviceInfo').getText(ast)+';',{loader:'ts'})).code;
const resolvers=[];const view=new Function('runDeviceInfoRefresh','appendDeviceDiagnosticLog','getDevicePageSnapshot','let refreshDeviceInfoPromise=null;'+wrapper+';return {refresh:refreshDeviceInfo,reset:()=>refreshDeviceInfoPromise=null,current:()=>refreshDeviceInfoPromise};')(()=>new Promise(resolve=>resolvers.push(resolve)),()=>{},()=>({}));
const first=view.refresh();assert.equal(view.refresh(),first);view.reset();const second=view.refresh();resolvers[0]();await first;assert.equal(view.current(),second);resolvers[1]();await second;assert.equal(view.current(),null);
console.log('PASS actual P065 refresh: account/device changes discard stale UI/cache/errors, old refresh completion cannot release newer single-flight lock');
