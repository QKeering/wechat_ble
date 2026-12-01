import assert from 'node:assert/strict';
import fs from 'node:fs';
import ts from 'typescript';
import {transform} from 'esbuild';
const source=fs.readFileSync('src/pagesA/mines/components/V2DetectionGuide.vue','utf8').split('<script setup lang="ts">')[1].split('</script>')[0];
const ast=ts.createSourceFile('guide.ts',source,ts.ScriptTarget.Latest,true);
const node=ast.statements.find(n=>ts.isFunctionDeclaration(n)&&n.name?.text==='load');
const code=(await transform(node.getText(ast),{loader:'ts'})).code;
const ref=value=>({value});
for(const mode of ['known','malformed','unsupported','offline','switched']){
 let session='A',calls=0;
 const capability=ref({state:'old'}),busy=ref(false),message=ref('');
 const request=async()=>{calls++;assert.equal(capability.value,null,'old capability cleared before request');if(mode==='offline')throw Error('offline');if(mode==='switched')session='B';return mode==='malformed'?{state:'partner_not_configured',projects:[]}:mode==='unsupported'?{state:'configured',projects:[{}],manualIntake:true}:{state:'partner_not_configured',projects:[],manualIntake:true};};
 const load=new Function('busy','message','capability','owner','reportRequest',`let generation=0;${code};return load;`)(busy,message,capability,()=>session,request);
 await load();assert.equal(calls,1);assert.equal(busy.value,false);assert.equal(capability.value?.state==='partner_not_configured',mode==='known');if(['malformed','unsupported','offline'].includes(mode))assert.ok(message.value);
}
console.log('PASS actual Mini detection capability: validated closed catalog, unsupported/malformed/network results unknown, stale capability removed, switched account ignored; no camera/upload');

const back=ast.statements.find(n=>ts.isFunctionDeclaration(n)&&n.name?.text==='handleBack'),backCode=(await transform(back.getText(ast),{loader:'ts'})).code;const step=ref('project');assert.equal(new Function('step','correctionOrigin','projectOrigin',backCode+';return handleBack;')(step,ref('overview'),ref('overview'))(),true);assert.equal(step.value,'overview');
const {parse}=await import('@vue/compiler-sfc'),{compile}=await import('@vue/compiler-dom'),Vue=await import('vue'),{renderToString}=await import('@vue/server-renderer');const {descriptor}=parse(fs.readFileSync('src/pagesA/mines/components/V2DetectionGuide.vue','utf8'));const render=new Function('Vue',compile(descriptor.template.content,{mode:'function',isCustomElement:t=>['view','text'].includes(t)}).code)(Vue);let actions=0;const app=Vue.createSSRApp({render,setup:()=>({step:'project',busy:false,capability:{state:'partner_not_configured'},message:'',emit:()=>actions++,load:()=>actions++})});app.config.warnHandler=()=>{};const html=await renderToString(app);for(const text of ['先弄清检测什么','项目能力待确认','费用、判读方、结果时效','真实检测暂未开放','返回已有记录继续'])assert.ok(html.includes(text));assert.match(html,/<button[^>]*disabled/);assert.equal(actions,0);
console.log('PASS actual Mini P083 project render and header return: capability boundary/disabled detection/records alternative; no automatic action');

for(const origin of ['overview','requirements','correction']){const step=ref('project');const back=new Function('step','correctionOrigin','projectOrigin',backCode+';return handleBack;')(step,ref('overview'),ref(origin));assert.equal(back(),true);assert.equal(step.value,origin);}
console.log('PASS Mini project capability returns to original overview/confirmation/correction step');

const correction=ast.statements.find(n=>ts.isFunctionDeclaration(n)&&n.name?.text==='openCorrection');const correctionCode=(await transform(correction.getText(ast),{loader:'ts'})).code;
for(const origin of ['overview','pending']){
 const step=ref('overview'),correctionOrigin=ref('pending'),correctionHelp=ref(true);new Function('step','correctionOrigin','correctionHelp',correctionCode+';return openCorrection;')(step,correctionOrigin,correctionHelp)(origin);assert.equal(step.value,'correction');assert.equal(correctionOrigin.value,origin);assert.equal(correctionHelp.value,false);
 const back=new Function('step','correctionOrigin','projectOrigin',backCode+';return handleBack;')(step,correctionOrigin,ref('overview'));assert.equal(back(),true);assert.equal(step.value,origin);
}
for(const correctionHelp of [false,true]){
 const app=Vue.createSSRApp({render,setup:()=>({step:'correction',busy:false,capability:null,message:'',correctionHelp,emit:()=>{throw Error('No action during render');},load:()=>{throw Error('No request during render');}})});app.config.warnHandler=()=>{};const html=await renderToString(app);assert.ok(html.includes('项目或样本需确认'));assert.ok(html.includes('图像不清晰'));assert.ok(html.includes('判读服务不可用'));assert.equal(html.includes('当前没有已上传图像'),correctionHelp);assert.ok(html.includes('保留当前已有报告与草稿'));
}
console.log('PASS actual Mini P059: overview/pending origins retained, prior help reset, correction rows/help do not imply uploaded images or discard drafts');

for(const value of [{},[],true,42,null]){const capability=ref(null),busy=ref(false),message=ref('');const load=new Function('busy','message','capability','owner','reportRequest',`let generation=0;${code};return load;`)(busy,message,capability,()=> 'A',async()=>({state:'partner_not_configured',projects:[],manualIntake:true,message:value}));await load();assert.equal(capability.value,null);assert.ok(message.value);}
for(const step of ['overview','photo','requirements','pending']){const app=Vue.createSSRApp({render,setup:()=>({step,busy:false,capability:null,message:'',infoOpen:false,permissions(){throw Error('Render must not navigate');},emit(){},load(){}})});app.config.warnHandler=()=>{};const html=await renderToString(app);if(step==='overview'){assert.ok(html.indexOf('项目与样本要求')<html.indexOf('查看拍摄引导'));assert.ok(!html.includes('可以先整理已有报告'));}if(step==='requirements'){assert.ok(html.indexOf('图像清晰度')<html.indexOf('项目与判读条件确认后才能提交'));assert.ok(html.indexOf('项目与判读条件确认后才能提交')<html.indexOf('尚未选择项目或图像，没有提交检测'));assert.match(html,/<button[^>]*disabled/);}if(step==='pending')assert.ok(html.includes('尚未提交'));}
console.log('PASS detection guide malformed message rejected; actual P051–P054 template hierarchy preserves unconfigured capability and disabled submission');
