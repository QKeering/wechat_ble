import assert from 'node:assert/strict';
import fs from 'node:fs';
import ts from 'typescript';
import {transform} from 'esbuild';
const source=fs.readFileSync('src/pages/webview-custom/webview-custom.vue','utf8').split('<script setup lang="ts">')[1].split('</script>')[0];
const ast=ts.createSourceFile('webview.ts',source,ts.ScriptTarget.Latest,true),n=ast.statements.find(n=>ts.isFunctionDeclaration(n)&&n.name?.text==='recoverXiaoqingAccess');
const code=(await transform(n.getText(ast),{loader:'ts'})).code;
for(const failure of [false,true]){let redirects=0,backs=0;const url={value:'old entry'},uni={redirectTo:options=>{redirects++;assert.equal(options.url,'/pagesA/mines/v2Center?section=accessRecovery');if(failure)options.fail();},navigateBack:()=>backs++};const run=new Function('url','uni','let recoveringAccess=false,webViewActive=true,leavingWebView=false;'+code+';return recoverXiaoqingAccess;')(url,uni);run();if(!failure)run();assert.equal(url.value,'');assert.equal(redirects,1);assert.equal(backs,failure?1:0);}
console.log('PASS actual access recovery: clears old webview before explicit recovery route, duplicate redirect guard, failed route falls back without loading old URL');

const enter=ast.statements.find(n=>ts.isExpressionStatement(n)&&ts.isCallExpression(n.expression)&&n.expression.expression.getText(ast)==='onLoad').expression.arguments[0],enterCode=(await transform('const enter='+enter.getText(ast)+';',{loader:'ts'})).code;
for(const [options,requests,recovered] of [[{xiaoqingTicket:'1',url:'https://example.invalid/page'},0,true],[{xiaoqingTicket:'1'},0,true],[{xiaoqingTicket:'1',url:'https://sh.qkeering.com.evil.invalid/xiaoqing3/'},0,true],[{xiaoqingTicket:'1',url:'https://sh.qkeering.com/xiaoqing3/'},1,false],[{url:'https://example.invalid/public'},0,false]]){let calls=0,blocked=0;const url={value:''},d={XIAOQING_TODAY_SCENE_ID:'xiaoqing_today',userStore:{userInfo:{id:4},token:'qa-local'},getTodaysVersion:()=> '20261106',url,requestH5Ticket:async()=>{calls++;return {ticket:'qa-only'}},buildXiaoqingTicketUrl:target=>target+'?ticket=qa-only',recoverXiaoqingAccess:()=>blocked++,uni:{getStorageSync:()=>'',removeStorage(){},showToast(){}}};await new Function(...Object.keys(d),'let webViewActive=true,leavingWebView=false;'+enterCode+';return enter;')(...Object.values(d))(options);assert.equal(calls,requests);assert.equal(blocked,recovered?1:0);if(recovered)assert.equal(url.value,'');if(requests)assert.ok(url.value.startsWith('https://sh.qkeering.com/xiaoqing3/'));}
console.log('PASS actual webview entry: missing/untrusted ticket destinations recover before issuing credential; trusted entry and generic no-ticket URL remain distinct');

for(const options of [{xiaoqingTicket:'1',url:'%'},{route:'%ZZ'},{url:{}},{handoff:'abc!def',xiaoqingTicket:'1'},{handoff:['abcdef']},{handoff:'x'.repeat(129)},{handoff:'valid-but-missing'}]){
 let requests=0,recovered=0,storageReads=0;const d={XIAOQING_TODAY_SCENE_ID:'xiaoqing_today',userStore:{userInfo:{id:4},token:'qa-local'},getTodaysVersion:()=> '20261106',url:{value:''},requestH5Ticket:async()=>{requests++;throw Error('must not request');},buildXiaoqingTicketUrl:()=>{throw Error('must not build');},recoverXiaoqingAccess:()=>recovered++,uni:{getStorageSync:()=>{storageReads++;return '';},removeStorage(){},showToast(){}}};
 await new Function(...Object.keys(d),'let webViewActive=true,leavingWebView=false;'+enterCode+';return enter;')(...Object.values(d))(options);assert.equal(requests,0);assert.equal(recovered,1);assert.equal(d.url.value,'');if(options.handoff&&options.handoff!=='valid-but-missing')assert.equal(storageReads,0);
}
{
 let requested=0,recovered=0;const d={XIAOQING_TODAY_SCENE_ID:'xiaoqing_today',userStore:{userInfo:{id:4},token:'qa-local'},getTodaysVersion:()=> '20261106',url:{value:''},requestH5Ticket:async()=>{requested++;return {ticket:'qa'};},buildXiaoqingTicketUrl:target=>target+'?ticket=qa',recoverXiaoqingAccess:()=>recovered++,uni:{getStorageSync:()=> 'https://sh.qkeering.com/xiaoqing3/',removeStorage(){},showToast(){}}};
 await new Function(...Object.keys(d),'let webViewActive=true,leavingWebView=false;'+enterCode+';return enter;')(...Object.values(d))({handoff:'qa-valid',route:'%ZZ',url:{ignored:true}});assert.equal(requested,1);assert.equal(recovered,0);
}
{
 const url={value:'old'},routes=[];const uni={redirectTo:o=>{routes.push('recovery');o.fail();},navigateBack:o=>{routes.push('back');o.fail();},reLaunch:o=>routes.push(o.url)};
 new Function('url','uni','let recoveringAccess=false,webViewActive=true,leavingWebView=false;'+code+';return recoverXiaoqingAccess;')(url,uni)();assert.equal(url.value,'');assert.deepEqual(routes,['recovery','back','/pages/awareness/awareness']);
}
console.log('PASS actual broken entry recovery: malformed encoding/identity/cache rejected before tickets, trusted handoff overrides irrelevant route parameters, failed recovery and back use home fallback');
const unloadNode=ast.statements.find(n=>ts.isExpressionStatement(n)&&n.getText(ast).startsWith('onUnload('));
const unloadCode=(await transform(unloadNode.getText(ast),{loader:'ts'})).code;
const leaveDecl=ast.statements.filter(ts.isVariableStatement).flatMap(n=>[...n.declarationList.declarations]).find(n=>n.name.getText(ast)==='leaveWebViewPage');
const leaveCode=(await transform('const '+leaveDecl.getText(ast)+';',{loader:'ts'})).code;
for(const mode of ['unloaded-success','unloaded-error','leaving-success','leaving-error']){
 let resolve,reject,unload,recovered=0,toasts=0;const target={value:''};
 const d={XIAOQING_TODAY_SCENE_ID:'xiaoqing_today',userStore:{userInfo:{id:4},token:'qa'},getTodaysVersion:()=> '20261106',url:target,requestH5Ticket:()=>new Promise((ok,no)=>{resolve=ok;reject=no;}),buildXiaoqingTicketUrl:target=>target+'?ticket=qa',recoverXiaoqingAccess:()=>recovered++,getCurrentPages:()=>[{},{}],uni:{navigateBack(){},reLaunch(){},showToast:()=>toasts++},onUnload:fn=>unload=fn};
 const run=new Function(...Object.keys(d),'let webViewActive=true,leavingWebView=false;'+enterCode+unloadCode+leaveCode+';return {enter,leaveWebViewPage};')(...Object.values(d));
 const flight=run.enter({url:'https://sh.qkeering.com/xiaoqing3/'});if(mode.startsWith('unloaded'))unload();else run.leaveWebViewPage();
 if(mode.endsWith('error'))reject(Error('late request'));else resolve({ticket:'late-unused'});await flight;
 assert.equal(target.value,'');assert.equal(recovered,0);assert.equal(toasts,0);
}
const backNode=ast.statements.find(n=>ts.isExpressionStatement(n)&&n.getText(ast).startsWith('onBackPress('));const backCode=(await transform(backNode.getText(ast),{loader:'ts'})).code;
{
 let handler,leaves=0;new Function('onBackPress','leaveWebViewPage',backCode)(fn=>handler=fn,()=>leaves++);assert.equal(handler({from:'navigateBack'}),false);assert.equal(leaves,0);assert.equal(handler({from:'backbutton'}),true);assert.equal(leaves,1);
}
for(const ticket of [true,123,{},['not-a-string'],'']){
 let recovered=0;const target={value:''};const d={XIAOQING_TODAY_SCENE_ID:'xiaoqing_today',userStore:{userInfo:{id:4},token:'qa'},getTodaysVersion:()=> '20261106',url:target,requestH5Ticket:async()=>({ticket}),buildXiaoqingTicketUrl:()=>{throw Error('invalid ticket must not be used');},recoverXiaoqingAccess:()=>recovered++,uni:{showToast(){}},console:{error(){},info(){}}};
 await new Function(...Object.keys(d),'let webViewActive=true,leavingWebView=false;'+enterCode+';return enter;')(...Object.values(d))({url:'https://sh.qkeering.com/xiaoqing3/'});assert.equal(recovered,1);assert.equal(target.value,'');
}
console.log('PASS actual WebView lifecycle: late ticket success/error after unload or back ignored, internal navigateBack not re-intercepted, malformed ticket never becomes URL');
