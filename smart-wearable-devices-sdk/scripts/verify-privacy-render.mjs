import assert from 'node:assert/strict';
import fs from 'node:fs';
import ts from 'typescript';
import {transform} from 'esbuild';
import {parse} from '@vue/compiler-sfc';
import {compile} from '@vue/compiler-dom';
import * as Vue from 'vue';
import {renderToString} from '@vue/server-renderer';
const source=fs.readFileSync('src/pagesA/mines/v2Center.vue','utf8'),{descriptor}=parse(source);
const ast=ts.createSourceFile('center.ts',descriptor.scriptSetup.content,ts.ScriptTarget.Latest,true);
const decl=ast.statements.filter(ts.isVariableStatement).flatMap(n=>[...n.declarationList.declarations]).find(n=>n.name.getText(ast)==='permissionText');
const logic=(await transform('const '+decl.getText(ast)+';',{loader:'ts'})).code;
const render=new Function('Vue',compile(descriptor.template.content,{mode:'function',isCustomElement:t=>['view','text','uv-icon'].includes(t)}).code)(Vue);
const scenarios=[{name:'closed'},{name:'device',device:true,permissions:{'scope.bluetooth':false,'scope.userLocation':true}},{name:'media',media:true,permissions:{'scope.camera':false}},{name:'unrequested',device:true,media:true,permissions:{}},{name:'failed',device:true,media:true,error:'权限读取失败，请重试'},{name:'busy',device:true,media:true,busy:true},{name:'withdrawal',withdrawal:true}];
for(const s of scenarios){
 let actions=0;const permission={value:s.permissions??null},permissionText=new Function('permission','t',logic+';return permissionText;')(permission,(key)=>key);
 const noop=()=>actions++;
 const context={t:(s)=>s,METABOLIC_OBSERVATION_ENABLED:false,wechatPermissionsSupported:true,toggleDevicePermissions:noop,toggleMediaPermissions:noop,displayStyle:{},motionClass:'',section:'privacy',title:'隐私与权限',back:noop,loading:false,error:s.error||'',devicePermissionsOpen:!!s.device,mediaPermissionsOpen:!!s.media,privacyExpanded:!!s.withdrawal,settingsBusy:!!s.busy,permissionText,managePermissions:noop,go:noop,load:noop};
 const app=Vue.createSSRApp({render,setup:()=>context});app.component('V13Header',{render:()=>Vue.h('header','隐私与权限')});app.component('V2XiaoqingManage',{render:()=>Vue.h('div','资料范围与记忆入口')});app.config.warnHandler=()=>{};
 const html=await renderToString(app);assert.equal(actions,0);assert.ok(html.includes('权限按需选择'));assert.ok(html.includes('权限关闭时的替代方式'));assert.ok(html.includes('查看消息与服务连接'));
 assert.equal(html.includes('>蓝牙权限</text>'),!!s.device);
 assert.equal(html.includes('头像、反馈图片和戒号识别照片'),!!s.media);
 assert.ok(!html.includes('录音权限'));
 assert.equal(html.includes('系统权限、服务用途授权分别管理'),!!s.withdrawal);
 if(s.name==='device'){assert.ok(html.includes('未允许'));assert.ok(html.includes('已允许'));}
 if(s.name==='media'){assert.ok(html.includes('未允许'));assert.ok(!html.includes('已允许'));}
 if(s.name==='unrequested')assert.ok(html.includes('尚未请求'));
 if(s.name==='failed'){assert.ok(html.includes(s.error));assert.ok(html.includes('尚未读取'));assert.ok(html.includes('重新读取'));assert.ok(!html.includes('已允许'));}
 if(s.name==='busy')assert.ok(html.includes('正在读取权限设置'));
}
console.log('PASS actual P067 template seven states: collapsed/device/media/not-requested/read-failed/busy/withdrawal; no render-time authorization, permission states stay distinct');
