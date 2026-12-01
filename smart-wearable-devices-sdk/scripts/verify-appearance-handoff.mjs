import assert from 'node:assert/strict';
import fs from 'node:fs';
import ts from 'typescript';
import {transform} from 'esbuild';
const source=fs.readFileSync('src/pagesA/mines/components/V2XiaoqingManage.vue','utf8').split('<script setup lang="ts">')[1].split('</script>')[0];
const ast=ts.createSourceFile('handoff.ts',source,ts.ScriptTarget.Latest,true);
const n=ast.statements.find(n=>ts.isFunctionDeclaration(n)&&n.name?.text==='open');const code=(await transform(n.getText(ast),{loader:'ts',target:'es2022'})).code;
for(const mode of ['approved','pending','wrong-version','report','invalid-report','diary','invalid-diary','reflection']){
 const values=new Map(),routes=[];const d={accessApproved:{value:true},localDate:()=> '2026-11-05',validDiaryDate:(v,t)=>v==='2026-10-22'&&v<=t,props:{diaryDate:mode==='diary'?'2026-10-22':mode==='invalid-diary'?'2999-01-01':undefined,reportId:mode==='report'?'a'.repeat(32):mode==='invalid-report'?'invalid':undefined},busy:{value:false},message:{value:''},user:{token:'local-test'},owner:()=> 'local-owner',getAiLabStatus:async()=>({status:mode==='pending'?0:1,jumpUrl:mode==='wrong-version'?'https://sh.qkeering.com/xiaoqing2/':'https://sh.qkeering.com/xiaoqing3/?v3View=memory'}),uni:{setStorageSync:(k,v)=>values.set(k,v),getStorageSync:k=>values.get(k),removeStorageSync:k=>values.delete(k),navigateTo:options=>{routes.push(options.url);options.success();}}};
 const open=new Function(...Object.keys(d),`let revision=0;${code};return open;`)(...Object.values(d));await open(mode==='reflection'?'reflection':['report','invalid-report','diary','invalid-diary'].includes(mode)?'scope':'display');
 assert.equal(routes.length,['approved','report','diary','reflection'].includes(mode)?1:0);assert.equal(d.busy.value,false);
 if(['approved','report','diary','reflection'].includes(mode)){assert.ok(routes[0].includes('xiaoqingTicket=1'));const target=[...values.values()][0];assert.equal(new URL(target).searchParams.get('v3View'),mode==='reflection'?'reflection':['report','diary'].includes(mode)?'scope':'display');assert.equal(new URL(target).searchParams.getAll('v3View').length,1);assert.ok(!target.includes('local-test'));if(mode==='diary')assert.equal(new URL(target).searchParams.get('v3Date'),'2026-10-22');if(mode==='report')assert.equal(new URL(target).searchParams.get('v3Report'),'a'.repeat(32));}
 else assert.ok(d.message.value);
}
console.log('PASS actual appearance handoff: approval gate, independent V3 boundary, display destination and single-use ticket flow');

for(const change of ['report','appearance','owner','diary','reflection']){
 const values=[],routes=[];let resolveStatus,session='A';
 const d={accessApproved:{value:true},props:{reportId:'a'.repeat(32),appearance:false},busy:{value:false},message:{value:''},user:{token:'QA'},owner:()=>session,getAiLabStatus:()=>new Promise(resolve=>resolveStatus=resolve),uni:{setStorageSync:()=>values.push('write'),getStorageSync:()=>'',navigateTo:()=>routes.push('route')}};
 const open=new Function(...Object.keys(d),`let revision=0;${code};return open;`)(...Object.values(d));const flight=open('scope');
 if(change==='report')d.props.reportId='b'.repeat(32);else if(change==='appearance')d.props.appearance=true;else if(change==='diary')d.props.diaryDate='2026-10-22';else if(change==='reflection')d.props.reflection=true;else session='B';
 resolveStatus({status:1,jumpUrl:'https://sh.qkeering.com/xiaoqing3/'});await flight;assert.deepEqual(values,[],'Changed context must not persist a handoff');assert.deepEqual(routes,[],'Old approval must not open a different selected report');assert.equal(d.busy.value,false);
}
console.log('PASS actual handoff context race: changed report/appearance/owner never writes or opens after old approval');

{
 const accessApproved={value:true},busy={value:false},message={value:''};const d={props:{},accessApproved,busy,message,user:{token:'test'},owner:()=> 'QA',getAiLabStatus:async()=>{throw Error('offline');},uni:{navigateTo:()=>{throw Error('must not open');}}};
 await new Function(...Object.keys(d),`let revision=0;${code};return open;`)(...Object.values(d))('scope');assert.equal(accessApproved.value,false);assert.equal(busy.value,false);assert.ok(message.value);
}
console.log('PASS fresh eligibility read failure hides previously visible management entry without opening a webview');
