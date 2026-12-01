import assert from 'node:assert/strict';import fs from 'node:fs';import ts from 'typescript';import {transform} from 'esbuild';
const js=(await transform(fs.readFileSync('src/pages/family/elderSummary.ts','utf8'),{loader:'ts',format:'esm'})).code;
const {elderMetricRows,elderBatteryText,elderSyncText}=await import('data:text/javascript;base64,'+Buffer.from(js).toString('base64'));
const missing=elderMetricRows(null,null,null,false,false,'unknown');assert.equal(missing[1].status,'待核对');assert.equal(missing[1].value,'--');assert.ok(!missing.some(row=>['正常','偏低','已连'].includes(row.status)));
const zero=elderMetricRows({heartRate:0,spo2:0},{sleepScore:0},{step:0},true,true,'0%');assert.equal(zero[0].value,'--');assert.equal(zero[1].value,'--');assert.equal(zero[2].value,0);assert.equal(zero[3].value,0);assert.equal(zero[4].value,'已绑定');
for(const value of [false,{},[],Infinity,-1,101])assert.equal(elderBatteryText({battery:value}),'电量尚未确认');assert.match(elderBatteryText({battery:0}),/0%/);
assert.equal(elderSyncText({updateTime:'2026-11-06T00:00:00Z'}),'最近完整同步时间尚未确认');assert.match(elderSyncText({lastSyncTime:'2026-11-06T00:00:00Z'}),/最近记录的同步时间/);
const source=fs.readFileSync('src/pages/family/elderHome.vue','utf8').split('<script setup lang="ts">')[1].split('</script>')[0],ast=ts.createSourceFile('elder.ts',source,ts.ScriptTarget.Latest,true),fn=ast.statements.filter(ts.isVariableStatement).flatMap(n=>[...n.declarationList.declarations]).find(n=>n.name.getText(ast)==='fetchData');
const code=(await transform('const '+fn.getText(ast)+';',{loader:'ts'})).code;
function setup(token='qa'){
 const ref=value=>({value}),wait=[],d={user:{token},owner:()=>d.user.token,loading:ref(false),deviceReady:ref(false),guardiansReady:ref(false),vital:ref(null),sleep:ref(null),motion:ref(null),device:ref(null),guardians:ref([]),invites:ref([]),getVitalSign:()=>new Promise(resolve=>wait.push(resolve)),getSleepOverview:async()=>({}),getMotionOverview:async()=>({}),getBindInfo:async()=>({mac:'qa'}),getFamilyGuardians:async()=>[],getFamilyInvites:async()=>[],validFamilyRows:rows=>Array.isArray(rows)};
 const api=new Function(...Object.keys(d),'let readRevision=0,active=true;'+code+';return {fetchData,leave(){active=false;readRevision++;}};')(...Object.values(d));return {d,api,wait};
}
const out=setup('');await out.api.fetchData();assert.equal(out.wait.length,0);assert.equal(out.d.guardiansReady.value,false);
for(const mutation of ['owner','unload']){const h=setup(),flight=h.api.fetchData();if(mutation==='owner')h.d.user.token='other';else h.api.leave();h.wait[0]({heartRate:77});await flight;assert.equal(h.d.vital.value,null);}
const latest=setup(),first=latest.api.fetchData(),second=latest.api.fetchData();latest.wait[1]({heartRate:88});await second;latest.wait[0]({heartRate:77});await first;assert.equal(latest.d.vital.value.heartRate,88);
console.log('PASS elder display: missing oxygen is unknown, zero steps/score retained, binding never claims connection, explicit sync timestamp only; logout/stale owner/unload/latest-read isolated');

const openNode=ast.statements.filter(ts.isVariableStatement).flatMap(n=>[...n.declarationList.declarations]).find(n=>n.name.getText(ast)==='openMeasure');const openCode=(await transform('const '+openNode.getText(ast)+';',{loader:'ts'})).code;
for(const token of ['', 'qa']){const calls=[];new Function('user','deviceReady','fetchData','uni',openCode+';openMeasure();')({token},{value:false},()=>calls.push('read'),{navigateTo:o=>calls.push(o.url)});assert.deepEqual(calls,token?['read']:['/pages/login/login']);}
console.log('PASS elder unknown device action rereads binding; logged-out action requests login, never claims unbound or starts sync');
