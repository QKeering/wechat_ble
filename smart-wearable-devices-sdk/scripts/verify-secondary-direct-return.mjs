import assert from 'node:assert/strict';import fs from 'node:fs';import ts from 'typescript';import {transform} from 'esbuild';
const cases=[['appearance.vue','back','/pages/mine/mine'],['components/V2PermissionAlternatives.vue','returnToTask','/pages/health/health'],['connectDevice.vue','returnToDevices','/pagesA/mines/device'],['onlineFeedback.vue','backToPrevious','/pages/mine/mine']];
for(const [file,name,destination] of cases){
 const text=fs.readFileSync('src/pagesA/mines/'+file,'utf8').split('<script setup lang="ts">')[1].split('</script>')[0],ast=ts.createSourceFile(file,text,ts.ScriptTarget.Latest,true),node=ast.statements.find(n=>ts.isFunctionDeclaration(n)&&n.name?.text===name);assert.ok(node);const code=(await transform(node.getText(ast),{loader:'ts'})).code;
 for(const mode of ['direct','stack','failed','thrown','unreadable']){
  const calls=[],fallback=o=>calls.push(o.url),d={getCurrentPages:()=>{if(mode==='unreadable')throw Error('stack');return Array(mode==='direct'?1:2);},uni:{switchTab:fallback,redirectTo:fallback,navigateBack:o=>{calls.push('back');if(mode==='failed')o.fail();if(mode==='thrown')throw Error('navigation');}}};
  new Function(...Object.keys(d),code+';'+name+'();')(...Object.values(d));assert.deepEqual(calls,['direct','unreadable'].includes(mode)?[destination]:mode==='stack'?['back']:['back',destination]);
 }
}
console.log('PASS four production page returns: direct entry, preserved stack, failed/thrown navigation and unavailable stack all retain documented fallback; no API/BLE actions');
