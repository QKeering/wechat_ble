import assert from 'node:assert/strict';
import fs from 'node:fs';
import ts from 'typescript';
import {transform} from 'esbuild';
import {parse} from '@vue/compiler-sfc';
import {compile} from '@vue/compiler-dom';
import * as Vue from 'vue';
import {renderToString} from '@vue/server-renderer';
const {descriptor}=parse(fs.readFileSync('src/appearance/V13Today.vue','utf8'));
const ast=ts.createSourceFile('today.ts',descriptor.scriptSetup.content,ts.ScriptTarget.Latest,true);
const names=['sleepParts','score','sleepUnconfirmed','hasSleep','dateLabel','difference','title'];
const declarations=ast.statements.filter(ts.isVariableStatement).flatMap(n=>[...n.declarationList.declarations]).filter(n=>names.includes(n.name.getText(ast))).map(n=>'const '+n.getText(ast)+';').join('\n');
const logic=(await transform(declarations,{loader:'ts'})).code;
const pref=(await transform(fs.readFileSync('src/appearance/preferences.ts','utf8'),{loader:'ts',format:'cjs'})).code;
const module={exports:{}};new Function('module','exports',pref)(module,module.exports);
const render=new Function('Vue',compile(descriptor.template.content,{mode:'function',isCustomElement:t=>['view','text','image'].includes(t)}).code)(Vue);
for(const item of [{minutes:342,score:63},{minutes:342,score:0},{minutes:342,score:null},{minutes:342,score:101},{minutes:342,score:-1},{minutes:0,score:63},{minutes:Infinity,score:63},{minutes:1500,score:63},{minutes:342,score:63,suspicious:true}]){
 const props={sleepMinutes:item.minutes,sleepScore:item.score,suspicious:!!item.suspicious,date:'2026-11-05',status:'测试状态',connected:false,showCycle:false,goalMinutes:480};
 const facts=new Function('computed','props','today','optionalNumber','durationParts','dailySleepMinutes','invalidDailySleepMinutes',logic+';return {sleepParts,score,sleepUnconfirmed,hasSleep,dateLabel,difference,title};')(Vue.computed,props,Vue.ref('2026-11-05'),module.exports.optionalNumber,module.exports.durationParts,module.exports.dailySleepMinutes,module.exports.invalidDailySleepMinutes);
 let actions=0;const context={...props,...facts,referenceOpen:false,panel:'today',today:'2026-11-05',displayStyle:{},motionClass:'',batteryLabel:'',feelingsOpen:false,feeling:'',saved:'',reviewOpen:false,records:[],todayMoreOpen:false,FEELINGS:[],emit:()=>actions++,openWeekReview:()=>actions++};
 const app=Vue.createSSRApp({render,setup:()=>context});app.config.warnHandler=()=>{};for(const name of ['V13Header','V2SmallPlan','AiLab','uv-icon'])app.component(name,{render:()=>null});
 const html=await renderToString(app);const valid=Number.isFinite(item.minutes)&&item.minutes>0&&item.minutes<=1440&&!item.suspicious;
 assert.equal(html.includes('本晚睡眠评分'),valid);assert.equal(html.includes('63 / 100'),valid&&item.score===63);assert.equal(html.includes('0 / 100'),valid&&item.score===0);assert.equal(html.includes('101 / 100'),false);assert.equal(html.includes('Infinity'),false);assert.equal(actions,0);assert.ok(html.includes('今晚的小计划'));assert.ok(html.includes('设备之外，也听听你'));
 if(!valid&&(item.suspicious||!Number.isFinite(item.minutes)||item.minutes>1440))assert.ok(html.includes('数据待确认'));
 if(valid&&(item.score==null||item.score<0||item.score>100))assert.ok(html.includes('暂无评分'));
 for(const expanded of [false,true]){
  context.panel='explain';context.referenceOpen=expanded;context.feeling=expanded?'还好':'';context.openReference=()=>actions++;
  const detail=Vue.createSSRApp({render,setup:()=>context});detail.config.warnHandler=()=>{};for(const name of ['V13Header','V2SmallPlan','AiLab','uv-icon'])detail.component(name,{render:()=>null});
  const output=await renderToString(detail);assert.equal(output.includes('feeling-quote'),expanded);assert.equal(output.includes('为什么和我的感受不同？'),expanded);assert.equal(output.includes('看看今天的下一步'),!expanded);assert.ok(output.includes('来源与个人参考'));assert.equal(output.includes('未提供参考窗口和有效样本时'),expanded);assert.equal(actions,0);
 }

}
console.log('PASS actual Today computed and template across 9 record states: valid/zero/missing/out-of-range scores, absent/nonfinite/overlong/suspicious sleep, base controls retained and no render-time action');
