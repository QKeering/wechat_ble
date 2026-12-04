import assert from 'node:assert/strict';
import fs from 'node:fs';
import {build} from 'esbuild';
import {parse} from '@vue/compiler-sfc';
import {compile} from '@vue/compiler-dom';
import * as Vue from 'vue';
import {renderToString} from '@vue/server-renderer';
await build({entryPoints:['src/appearance/sleepReview.ts'],bundle:true,platform:'node',format:'esm',outfile:'node_modules/.cache/review-summary-render.mjs'});
const {reviewSummary,reviewDates,clock}=await import('../node_modules/.cache/review-summary-render.mjs');
await build({entryPoints:['src/appearance/preferences.ts'],bundle:true,platform:'node',format:'esm',outfile:'node_modules/.cache/review-summary-preferences.mjs'});
const {durationText,durationParts}=await import('../node_modules/.cache/review-summary-preferences.mjs');
const {descriptor}=parse(fs.readFileSync('src/appearance/V13SleepReview.vue','utf8'));
const render=new Function('Vue',compile(descriptor.template.content,{mode:'function',isCustomElement:t=>['view','text','scroll-view'].includes(t)}).code)(Vue);
for(const kind of ['available','partial','missing','failed','review','loading']){
 const rows=reviewDates('2026-11-05',7).map((date,i)=>({date,minutes:kind==='available'?389:kind==='partial'&&i===0?342:null,start:'',end:'',failed:kind==='failed',suspicious:kind==='review'}));
 const summary=reviewSummary(rows),average=summary.minutes==null?null:{minutes:summary.minutes,count:summary.count};let actions=0;
 const app=Vue.createSSRApp({render,setup:()=>({date:'2026-11-05',days:7,displayStyle:{},motionClass:'',rows,summary,average,averageParts:durationParts(average?.minutes),selectedDate:'2026-11-05',selected:rows[6],scale:540,loading:kind==='loading',error:kind==='failed'?'读取失败':'',sourceOpen:false,reviewDates,clock,durationText,selectRange:()=>actions++,load:()=>actions++,emit:()=>actions++})});app.config.warnHandler=()=>{};
 const html=await renderToString(app);assert.equal(html.includes('已读取时长的平均值'),!!average);assert.equal(html.includes('class="duration-unit"'),!!average);assert.equal(html.includes('暂无可计算平均时长'),!average&&kind!=='loading');assert.equal(html.includes('正在读取睡眠记录'),kind==='loading');assert.equal(actions,0);
 if(kind==='available'){assert.equal(average.minutes,389);assert.equal(average.count,7);assert.ok(html.includes('7晚有可用时长'));}
 if(kind==='partial'){assert.equal(average.minutes,342);assert.equal(average.count,1);assert.ok(html.includes('6晚暂无时长'));}
 if(kind==='review')assert.ok(html.includes('记录待核对，未参与平均'));
}
console.log('PASS P012 actual template and summary: prominent hour/minute average with reported-duration count; missing/failed/review/loading remain distinct; no rendering writes');

await build({entryPoints:['src/appearance/sleepBand.ts'],bundle:true,platform:'node',format:'esm',outfile:'node_modules/.cache/review-record-band.mjs'});
const {sleepBand}=await import('../node_modules/.cache/review-record-band.mjs');
const record=parse(fs.readFileSync('src/appearance/V13SleepRecord.vue','utf8')).descriptor;
const recordRender=new Function('Vue',compile(record.template.content,{mode:'function',isCustomElement:t=>['view','text'].includes(t)}).code)(Vue);
for(const kind of ['known','without-awake','missing']){
 const points=kind==='missing'?[]:[{startTime:'23:00',endTime:'01:00',stageCode:3},...(kind==='known'?[{startTime:'01:00',endTime:'01:20',stageCode:1}]:[]),{startTime:'01:40',endTime:'03:00',stageCode:4}];
 const band=sleepBand(points,'23:00','03:00'),awakeMinutes=band.filter(p=>p.stage==='awake').reduce((sum,p)=>sum+p.minutes,0);
 const app=Vue.createSSRApp({render:recordRender,setup:()=>({displayStyle:{},motionClass:'',date:'2026-11-05',minutes:200,sleepParts:{hours:3,minutes:20},recordNeedsReview:false,difference:'',goal:null,definitions:()=>{},feelings:()=>{},emit:()=>{},band,segment:{startTime:'23:00',endTime:'03:00'},awakeMinutes,awakeOpen:true,signals:[],returnLabel:'',sourceOpen:false,expanded:false,durationText,clock})});app.config.warnHandler=()=>{};app.component('uv-icon',{render:()=>null});
 const html=await renderToString(app);assert.equal(html.includes('收起清醒片段说明'),kind!=='missing');assert.equal(html.includes('明确标为清醒的片段'),kind==='known');assert.equal(html.includes('不代表整晚没有清醒'),kind==='without-awake');
 assert.equal(awakeMinutes,kind==='known'?20:0);assert.equal(html.replace(/<[^>]*>/g,'').replace(/\s+/g,'').includes(('灰蓝 · 清醒 '+durationText(20)).replace(/\s+/g,'')),kind==='known');
}
console.log('PASS P011 actual disclosure template: explicit awake intervals only; gaps excluded and missing awake not declared zero awakenings');
