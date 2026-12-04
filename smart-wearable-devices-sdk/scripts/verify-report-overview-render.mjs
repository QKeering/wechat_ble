import assert from 'node:assert/strict';
import fs from 'node:fs';
import {parse} from '@vue/compiler-sfc';
import {compile} from '@vue/compiler-dom';
import * as Vue from 'vue';
import {renderToString} from '@vue/server-renderer';
async function render(file,context){context={...Object.fromEntries(['edit','detail','load','loadMore','emit','project','date','preview','save','withdraw','uniRecords'].map(key=>[key,()=>{throw Error('Rendering must not execute an action');}])),...context};const template=parse(fs.readFileSync(file,'utf8')).descriptor.template.content;const view=new Function('Vue',compile(template,{mode:'function',isCustomElement:t=>['view','text','picker'].includes(t)}).code)(Vue);const app=Vue.createSSRApp({render:view,setup:()=>context});app.config.warnHandler=()=>{};return renderToString(app);}
for(const ready of [false,true]){
 const html=await render('src/pagesA/mines/components/V2ReportRecords.vue',{stage:'list',ready,busy:false,message:'',items:[],pending:null,total:0,hasMore:false,paginationKnown:true});
 assert.ok(html.indexOf('了解检测流程')<html.indexOf('历史记录与可比趋势'));assert.ok(html.indexOf('历史记录与可比趋势')<html.indexOf('整理一份已有报告'));assert.ok(html.includes('不由试纸照片直接计算生物年龄'));
 assert.ok(html.includes('report-state-note'));assert.ok(html.includes('历史记录与可比趋势'));assert.ok(html.includes(ready?'尚无报告记录':'报告记录尚未确认'));assert.equal(html.includes('尚无报告记录'),ready);
}
for(const chosen of [false,true]){
 const filter={project:chosen?'QA project':'',from:chosen?'2026-10-01':'',to:''};
 const html=await render('src/pagesA/mines/components/V2ReportHistory.vue',{ready:true,items:[],filter,filtersOpen:chosen,projects:['全部项目','QA project'],result:{items:[],unknownDates:0,error:''},busy:false,hasMore:false,paginationKnown:true,total:0,expanded:false});
 assert.ok(html.includes('history-state-note'));assert.ok(html.includes('暂不生成可比趋势'));assert.equal(html.includes('起始日期'),chosen);if(chosen){assert.ok(html.includes('2026-10-01'));assert.ok(html.includes('QA project'));}
}
console.log('PASS actual Mini P050/P058 templates: confirmed empty/read unknown separated, source card/history row and retained expanded criteria');
