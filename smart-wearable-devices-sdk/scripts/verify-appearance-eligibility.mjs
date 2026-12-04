import assert from 'node:assert/strict';
import fs from 'node:fs';
import ts from 'typescript';
import {transform} from 'esbuild';
import {parse} from '@vue/compiler-sfc';
import {compile} from '@vue/compiler-dom';
import * as Vue from 'vue';
import {renderToString} from '@vue/server-renderer';
const source=fs.readFileSync('src/pagesA/mines/components/V2XiaoqingManage.vue','utf8'),{descriptor}=parse(source),ast=ts.createSourceFile('manage.ts',descriptor.scriptSetup.content,ts.ScriptTarget.Latest,true);
const fn=ast.statements.find(n=>ts.isFunctionDeclaration(n)&&n.name?.text==='checkAccess');const code=(await transform(fn.getText(ast),{loader:'ts',target:'es2022'})).code;
const create=d=>new Function('d',`let accessRevision=0;const {props,user,owner,getAiLabStatus,accessApproved}=d;${code};return checkAccess;`)(d);
for(const [token,status,approved,calls] of [['',1,false,0],['token',1,true,1],['token',0,false,1],['token','1',false,1],['token',null,false,1]]){
 let requests=0;const d={props:{appearance:true},user:{token},owner:()=> 'QA',accessApproved:{value:true},getAiLabStatus:async()=>{requests++;return {status};}};await create(d)();assert.equal(d.accessApproved.value,approved);assert.equal(requests,calls);
}
let owner='A';const tasks=[],flag={value:false},props={appearance:true};const check=create({props,user:{token:'token'},owner:()=>owner,accessApproved:flag,getAiLabStatus:()=>new Promise(resolve=>tasks.push(resolve))});
const old=check(),fresh=check();tasks[1]({status:1});await fresh;tasks[0]({status:0});await old;assert.equal(flag.value,true);
const switched=check();owner='B';tasks[2]({status:1});await switched;assert.equal(flag.value,false);
const changed=check();props.appearance=false;tasks[3]({status:1});await changed;assert.equal(flag.value,false);
const render=new Function('Vue',compile(descriptor.template.content,{mode:'function',isCustomElement:t=>['view','text','uv-icon'].includes(t)}).code)(Vue);
for(const approved of [false,true]){const app=Vue.createSSRApp({render,setup:()=>({reflection:false,appearance:true,accessApproved:approved,compact:false,scopeOnly:false,busy:false,message:'',diaryDate:null,reportId:null,open:()=>{throw Error('no action during render');},serviceStatus:()=>{}})});app.config.warnHandler=()=>{};const html=await renderToString(app);assert.equal(html.includes('小轻形象'),approved);}
console.log('PASS actual appearance entry: hidden until numeric approval, no request logged out, current account/context/latest read only, real template visibility gated; no handoff issued');

for(const variant of [{},{reflection:true},{compact:true},{reportId:'a'.repeat(32)},{diaryDate:'2026-11-05'}]){
 for(const approved of [false,true]){
  const app=Vue.createSSRApp({render,setup:()=>({reflection:false,appearance:false,accessApproved:approved,compact:false,scopeOnly:false,busy:false,message:'',diaryDate:null,reportId:null,...variant,open:()=>{throw Error('no action during render');},serviceStatus:()=>{}})});app.config.warnHandler=()=>{};
  const html=await renderToString(app);assert.equal(/本次 AI 资料范围|本次资料范围|带这份报告|核对本次日记|如果困扰持续/.test(html),approved);
 }
 const flag={value:false};await create({props:variant,user:{token:'test'},owner:()=> 'QA',accessApproved:flag,getAiLabStatus:async()=>({status:1})})();assert.equal(flag.value,true);
}
console.log('PASS generic scope/memory, compact, report and diary entries use same approval gate; underlying basic pages are not gated');
