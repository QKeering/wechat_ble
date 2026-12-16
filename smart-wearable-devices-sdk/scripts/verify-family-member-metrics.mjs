import assert from 'node:assert/strict';import fs from 'node:fs';import {transform} from 'esbuild';
const s=fs.readFileSync('src/pages/family/memberDetail.vue','utf8');const code=(await transform(s.slice(s.indexOf('const member=computed'),s.indexOf('const fetchDashboard=')),{loader:'ts'})).code;
const ready={value:true},dashboard={value:{member:{status:'active',permissions:{sleep:true}},summary:{sleepScore:0,heartRateAvg:80},device:{mac:'secret'},alerts:[{title:'hidden'}]}};
const computed=fn=>({get value(){return fn()}});const d=new Function('ready','dashboard','computed','t','hasBoundRingIdentity','getBoundRingIdentity',code+';return {metricCards,alertCount,device,overallStatus};')(ready,dashboard,computed,x=>x,()=>true,()=> 'secret');
assert.equal(d.metricCards.value[0].value,'未共享');assert.equal(d.metricCards.value[2].value,0);assert.equal(d.alertCount.value,0);assert.deepEqual(d.device.value,{});assert.ok(!d.overallStatus.value.includes('平稳'));
dashboard.value.member.permissions={sleep:true,alerts:true};assert.equal(d.alertCount.value,1);assert.ok(!s.includes('alert.title')&&!s.includes('alert.content'));
dashboard.value.member.permissions={sleep:true};
dashboard.value.member.status='paused';assert.ok(d.metricCards.value.every(x=>x.value==='未共享'));ready.value=false;assert.ok(d.metricCards.value.every(x=>x.value==='未共享'));console.log('PASS member detail: explicit active permission only; zero retained, paused/unread data hidden, alerts shown as count only, no health inference');

ready.value=true;dashboard.value.member={status:'active',permissions:{sleep:true,motion:true,vitalSigns:true}};
for(const [input,expected] of [[0,0],[100,100],[72.4,72],['80',80],[101,'--'],[100.4,'--'],[-1,'--'],[Infinity,'--'],[null,'--'],[true,'--'],[[], '--'],['', '--']]){
 dashboard.value.summary={sleepScore:input,motionScore:input,spo2Avg:input};
 for(const index of [1,2,3])assert.equal(d.metricCards.value[index].value,expected);
}
dashboard.value.member.permissions={};assert.ok(d.metricCards.value.every(item=>item.value==='未共享'));
console.log('PASS member detail scores and percentage remain within 0..100; invalid values withheld before rounding, zero retained and permissions still mask all data');
