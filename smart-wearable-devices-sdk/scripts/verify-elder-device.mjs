import assert from 'node:assert/strict';import fs from 'node:fs';import ts from 'typescript';import {transform} from 'esbuild';
const moduleCode=(await transform(fs.readFileSync('src/pages/family/elderSummary.ts','utf8'),{loader:'ts',format:'esm'})).code;const {elderBoundSnapshot,elderSyncText}=await import('data:text/javascript;base64,'+Buffer.from(moduleCode).toString('base64'));
const bound={mac:'B0:06:02:25:11:D9',deviceName:'Bound',battery:20,updateTime:'2026-11-06T00:00:00Z'},other={mac:'B0:06:02:25:11:DA',deviceName:'Other'};
assert.equal(elderBoundSnapshot(null,bound,{battery:99},true),null);assert.deepEqual(elderBoundSnapshot({},bound,{battery:99},true),{});
for(const fresh of [false,true]){const value=elderBoundSnapshot(bound,other,{battery:99},fresh);assert.equal(value.battery,20);assert.equal(value.deviceName,'Bound');assert.equal(elderSyncText(value),'最近完整同步时间尚未确认');}
assert.equal(elderBoundSnapshot(bound,{mac:'b006022511d9'},{battery:0},true).battery,0);assert.equal(elderBoundSnapshot(bound,bound,{battery:101},true).battery,20);assert.equal(elderBoundSnapshot(bound,bound,{battery:99},false).battery,20);
const source=fs.readFileSync('src/pages/family/elderDevice.vue','utf8').split('<script setup lang="ts">')[1].split('</script>')[0],ast=ts.createSourceFile('device.ts',source,ts.ScriptTarget.Latest,true),decl=ast.statements.filter(ts.isVariableStatement).flatMap(n=>[...n.declarationList.declarations]).find(n=>n.name.getText(ast)==='fetchData');const code=(await transform('const '+decl.getText(ast)+';',{loader:'ts'})).code;
function setup(token='qa'){
 const ref=value=>({value}),wait=[],d={userStore:{token},owner:()=>d.userStore.token,loading:ref(false),bindingReady:ref(false),guardiansReady:ref(false),boundDevice:ref(null),guardians:ref([]),getBindInfo:()=>new Promise(resolve=>wait.push(resolve)),getFamilyGuardians:async()=>[],validFamilyRows:rows=>Array.isArray(rows)};
 const api=new Function(...Object.keys(d),'let readRevision=0,active=true;'+code+';return {fetchData,leave(){active=false;readRevision++;}};')(...Object.values(d));return {d,api,wait};
}
const out=setup('');await out.api.fetchData();assert.equal(out.wait.length,0);assert.equal(out.d.bindingReady.value,false);
for(const mode of ['owner','unload']){const h=setup(),flight=h.api.fetchData();if(mode==='owner')h.d.userStore.token='other';else h.api.leave();h.wait[0](bound);await flight;assert.equal(h.d.boundDevice.value,null);}
const h=setup(),first=h.api.fetchData(),second=h.api.fetchData();h.wait[1](bound);await second;h.wait[0](other);await first;assert.equal(h.d.boundDevice.value.deviceName,'Bound');
console.log('PASS elder device: binding never synthesized from cache, local battery requires matching fresh device, sync time not inferred; login/owner/unload/latest-read guarded');
