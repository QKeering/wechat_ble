import ts from 'typescript';
import {transform} from 'esbuild';
import assert from 'node:assert/strict';
import fs from 'node:fs';
import {parse} from '@vue/compiler-sfc';
import {compile} from '@vue/compiler-dom';
import * as Vue from 'vue';
import {renderToString} from '@vue/server-renderer';
async function render(file,context){context={...Object.fromEntries(['edit','detail','load','loadMore','emit','project','date','preview','save','withdraw','uniRecords'].map(key=>[key,()=>{throw Error('Rendering must not execute an action');}])),...context};const template=parse(fs.readFileSync(file,'utf8')).descriptor.template.content;const view=new Function('Vue',compile(template,{mode:'function',isCustomElement:t=>['view','text','picker'].includes(t)}).code)(Vue);const app=Vue.createSSRApp({render:view,setup:()=>context});app.config.warnHandler=()=>{};return renderToString(app);}

const moduleCode=(await transform(fs.readFileSync('src/pagesA/mines/components/syncStatus.ts','utf8'),{loader:'ts',format:'esm'})).code;
const {syncStatus}=await import('data:text/javascript;base64,'+Buffer.from(moduleCode).toString('base64'));
const source=fs.readFileSync('src/pagesA/mines/components/V2SyncStatus.vue','utf8'),script=source.split('<script setup lang="ts">')[1].split('</script>')[0],ast=ts.createSourceFile('sync.ts',script,ts.ScriptTarget.Latest,true);
const watchNode=ast.statements.find(n=>ts.isExpressionStatement(n)&&n.getText(ast).startsWith('watch('));const watchCode=(await transform(watchNode.getText(ast),{loader:'ts'})).code;
for(const [matched,connected,history,upload] of [[false,true,'failed','success'],[true,false,undefined,'idle'],[true,true,'pending','uploading'],[true,true,'completed','success'],[true,true,'failed','idle'],[true,true,'completed','failed']]){
 const state=syncStatus(matched,connected,history,upload),titles=[];
 new Function('watch','state','emit',watchCode)((getter,fn)=>fn(getter()),{value:state},(event,value)=>{assert.equal(event,'title');titles.push(value);});assert.deepEqual(titles,[state.failed?'同步与记录':'设备与同步']);
 const html=await render('src/pagesA/mines/components/V2SyncStatus.vue',{state,bound:{deviceName:'QA ring'},detailsOpen:true,recoveryOpen:true,go:()=>{throw Error('No navigation during render');},records:()=>{throw Error('No navigation during render');}});
 assert.ok(html.includes(state.connection));assert.ok(html.includes(state.reading));assert.ok(html.includes(state.uploading));assert.ok(html.includes('时间尚未确认'));assert.ok(html.includes(state.failed?'这次没同步好':'连接与同步'));assert.ok(!html.includes('完整同步已成功'));
}
console.log('PASS actual P062/P070 templates and title watcher: six stage combinations, unknown full-sync time and separate connection/read/upload states retained');
for(const failed of [true,false]){const state=syncStatus(true,true,failed?'failed':'completed','idle');const html=await render('src/pagesA/mines/components/V2SyncStatus.vue',{state,bound:{},detailsOpen:false,recoveryOpen:false,go(){throw Error('No navigation during render');},records(){throw Error('No navigation during render');}});assert.equal(html.includes('戒指绑定与连接'),!failed);assert.equal(html.includes('固件与设备操作'),!failed);assert.ok(html.indexOf('检查连接与同步')<html.indexOf('查看已有历史'));assert.ok(html.indexOf('查看已有历史')<html.indexOf('先记录今天的感受'));assert.ok(html.indexOf('先记录今天的感受')<html.indexOf('同步失败与恢复'));}
console.log('PASS P070 failed sync initial hierarchy: recovery primary then existing history and voluntary feeling; normal device overview retained');
