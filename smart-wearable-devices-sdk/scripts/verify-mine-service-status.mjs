import assert from 'node:assert/strict';
import fs from 'node:fs';
import {stripTypeScriptTypes} from 'node:module';
const source=fs.readFileSync('src/appearance/V13Mine.vue','utf8');
const a=source.indexOf('async function loadServiceStatus()'),b=source.indexOf('\nwatch(',a);
const code=stripTypeScriptTypes(source.slice(a,b).replace('(import.meta as any).env?.VITE_API_BASE','""'),{mode:'transform'});
function harness(){const user={token:'qa',userInfo:{id:1}},caption={value:''},calls=[];const load=new Function('user','serviceCaption','uni',"let serviceRevision=0,serviceFlight='';"+code+';return loadServiceStatus;')(user,caption,{request:r=>calls.push(r)});return {user,caption,calls,load};}
for(const [status,label] of [[-1,'未申请'],[0,'审核中'],[1,'已开放'],[2,'未通过'],[null,'状态待核对'],['1','状态待核对'],[8,'状态待核对']]){
 const h=harness();await h.load();await h.load();assert.equal(h.calls.length,1);assert.equal(h.caption.value,'正在读取…');
 h.calls[0].success({statusCode:200,data:{code:200,data:{status}}});assert.equal(h.caption.value,label);h.calls[0].complete();await h.load();assert.equal(h.calls.length,2);
}
for(const failure of ['network','malformed','http']){const h=harness();await h.load();if(failure==='network')h.calls[0].fail();else h.calls[0].success({statusCode:failure==='http'?500:200,data:{code:200}});assert.equal(h.caption.value,'状态待核对');}
const h=harness();await h.load();h.user.token='';h.user.userInfo.id=null;await h.load();assert.equal(h.caption.value,'登录后查看');h.calls[0].success({statusCode:200,data:{code:200,data:{status:1}}});h.calls[0].complete();assert.equal(h.caption.value,'登录后查看');
h.user.token='qa-other';h.user.userInfo.id=2;await h.load();assert.equal(h.calls.length,2);h.calls[1].success({statusCode:200,data:{code:200,data:{status:0}}});assert.equal(h.caption.value,'审核中');
console.log('PASS actual mine service status: strict values, pending dedup, failure unknown, logout/changed-owner late response isolation');

const repeat=harness();await repeat.load();repeat.user.token='';await repeat.load();repeat.user.token='qa';await repeat.load();assert.equal(repeat.calls.length,2,'Returning to same identity after logout must not retain an abandoned flight');

const {parse}=await import('@vue/compiler-sfc'),{compile}=await import('@vue/compiler-dom'),Vue=await import('vue'),{renderToString}=await import('@vue/server-renderer');
const {descriptor}=parse(source),render=new Function('Vue',compile(descriptor.template.content,{mode:'function',isCustomElement:t=>['view','text','uv-icon'].includes(t)}).code)(Vue);
const menus=new Function('return '+source.match(/const menus = (\[[\s\S]*?\n\]);/)[1])(),tools=new Function('return '+source.match(/const tools = (\[[\s\S]*?\n\]);/)[1])();
for(const [label,loggedIn,connected] of [['未申请',true,false],['审核中',true,true],['已开放',true,true],['未通过',true,false],['状态待核对',true,false],['登录后查看',false,false]]){
 let actions=0;const context={ringImage:'/static/images/mine/logo3.png',displayStyle:{},motionClass:'',nickname:'QA-current-account',connectedText:connected?'已连接':'未连接',battery:'0%',loggedIn,version:'QA',showTools:false,serviceCaption:label,menus,tools,emit:()=>actions++};
 const app=Vue.createSSRApp({render,setup:()=>context});app.component('V13Header',{render:()=>Vue.h('header','我的')});app.config.warnHandler=()=>{};const html=await renderToString(app);assert.equal(actions,0);assert.ok(html.includes(label));assert.equal(html.includes('QA-current-account'),loggedIn);assert.equal(html.includes('电量0%'),connected);assert.ok(html.includes('形象与显示'));assert.ok(html.includes('资料、隐私与权限'));assert.ok(html.includes('计划与提醒'));assert.ok(html.includes('亲友关怀'));assert.ok(!html.includes('重新连接当前戒指'));
}
console.log('PASS actual Mine template six account/service states: current profile only when logged in, real zero battery only while connected, documented menus and collapsed tools; no render-time action');

{let calls=0;const user={token:'qa',userInfo:{id:1}},caption={value:''};const load=new Function('user','serviceCaption','uni',"let serviceRevision=0,serviceFlight='';"+code+';return loadServiceStatus;')(user,caption,{request:()=>{calls++;throw Error('request unavailable');}});await assert.doesNotReject(load);assert.equal(caption.value,'状态待核对');await load();assert.equal(calls,2);assert.equal(caption.value,'状态待核对');}
console.log('PASS synchronous service request failure releases dedup lock, leaves unknown state and allows explicit reread');
