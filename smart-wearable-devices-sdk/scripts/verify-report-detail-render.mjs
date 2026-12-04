import {transform} from 'esbuild';
import assert from 'node:assert/strict';
import fs from 'node:fs';
import {parse} from '@vue/compiler-sfc';
import {compile} from '@vue/compiler-dom';
import * as Vue from 'vue';
import {renderToString} from '@vue/server-renderer';
async function render(file,context){context={...Object.fromEntries(['edit','detail','load','loadMore','emit','project','date','preview','save','withdraw','uniRecords'].map(key=>[key,()=>{throw Error('Rendering must not execute an action');}])),...context};const template=parse(fs.readFileSync(file,'utf8')).descriptor.template.content;const view=new Function('Vue',compile(template,{mode:'function',isCustomElement:t=>['view','text','picker'].includes(t)}).code)(Vue);const app=Vue.createSSRApp({render:view,setup:()=>context});app.config.warnHandler=()=>{};return renderToString(app);}

const code=(await transform(fs.readFileSync('src/pagesA/mines/components/reportSource.ts','utf8'),{loader:'ts',format:'esm'})).code;
const helpers=await import('data:text/javascript;base64,'+Buffer.from(code).toString('base64'));
const source=fs.readFileSync('src/pagesA/mines/components/V2ReportSourceDetails.vue','utf8');const metadata=new Function(source.split('const metadata=')[1].split(';')[0].replace(/^/,'return '))();
const record={id:'qa-original',version:3,validity:'review_required',quality:'user_declared_not_verified',withdrawn:false,declared:{result:0,unit:'original-unit',referenceSource:'QA reference',projectName:'QA report',sampledAt:'2026-11-01T00:30:00Z',timezone:'-02:00'}};
for(const referenceOpen of [false,true]){
 const html=await render('src/pagesA/mines/components/V2ReportSourceDetails.vue',{...helpers,record,limits:false,metadata,referenceOpen,expanded:true,sourceOpen:true});
 assert.ok(html.includes('report-result-value'));assert.ok(html.includes('original-unit'));assert.ok(html.includes('第3版'));assert.ok(html.includes('2026-10-31 22:30:00'));assert.equal(html.includes('QA reference'),referenceOpen);assert.ok(html.includes('原报告单位'));
}
const empty=await render('src/pagesA/mines/components/V2ReportSourceDetails.vue',{...helpers,record:{...record,withdrawn:true,declared:{}},limits:false,metadata,referenceOpen:false,expanded:false,sourceOpen:false});assert.ok(empty.includes('—'));assert.ok(empty.includes('已停止使用'));
console.log('PASS actual Mini P055 result/metadata rendering: original zero/unit/version/time retained, reference disclosure independent, withdrawn/missing states distinct');

for(const limitsExpanded of [false,true]){
 const html=await render('src/pagesA/mines/components/V2ReportSourceDetails.vue',{...helpers,record,limits:true,metadata,limitsExpanded,referenceOpen:false,expanded:false,sourceOpen:false});assert.ok(html.includes('无需开通小轻'));assert.ok(html.includes('了解带报告问小轻'));assert.ok(html.includes('返回本次报告'));assert.equal(html.includes('同时变化不代表因果'),limitsExpanded);assert.ok(html.includes('QA reference'));
}
assert.ok(fs.readFileSync('src/pagesA/mines/components/V2ReportRecords.vue','utf8').includes('@carry="stage=\'carry\'"'));
console.log('PASS actual P056 Mini: independent explanation, optional ring comparison, same-report return and explicit carry event connected');
for(const withdrawn of [true,false])for(const validity of ['withdrawn','review_required']){const html=await render('src/pagesA/mines/components/V2ReportSourceDetails.vue',{...helpers,record:{...record,withdrawn,validity},limits:true,metadata,limitsExpanded:false});assert.equal(html.includes('了解带报告问小轻'),!withdrawn&&validity!=='withdrawn');assert.equal(html.includes('该报告当前不可带入'),withdrawn||validity==='withdrawn');}
const ordered=await render('src/pagesA/mines/components/V2ReportSourceDetails.vue',{...helpers,record,limits:false,metadata,referenceOpen:false,expanded:false,sourceOpen:false});assert.ok(ordered.indexOf('检测项目与单位')<ordered.indexOf('参考依据'));assert.ok(ordered.indexOf('参考依据')<ordered.indexOf('检测时间与结果来源'));
console.log('PASS P055 source hierarchy and P056 withdrawn/invalidated report cannot offer carry entry');
