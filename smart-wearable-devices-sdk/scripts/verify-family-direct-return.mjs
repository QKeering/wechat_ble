import assert from 'node:assert/strict';import fs from 'node:fs';import ts from 'typescript';import {transform} from 'esbuild';
for(const file of ['family.vue','acceptInvite.vue','careDetail.vue']){
 const source=fs.readFileSync('src/pages/family/'+file,'utf8').split('<script setup lang="ts">')[1].split('</script>')[0],ast=ts.createSourceFile(file,source,ts.ScriptTarget.Latest,true),fn=ast.statements.find(n=>ts.isFunctionDeclaration(n)&&n.name?.text==='goBack');assert.ok(fn);const code=(await transform(fn.getText(ast),{loader:'ts'})).code;
 for(const mode of ['direct','stack','failure','throw','fallback-failure']){
  const calls=[],d={getCurrentPages:()=>Array(['direct','fallback-failure'].includes(mode)?1:2),uni:{switchTab:o=>calls.push(o.url),redirectTo:o=>{calls.push(o.url);if(mode==='fallback-failure')o.fail();},navigateBack:o=>{calls.push('back');if(mode==='failure')o.fail();if(mode==='throw')throw Error('navigation');}}};
  new Function(...Object.keys(d),code+';goBack();')(...Object.values(d));const home=file==='family.vue'?'/pages/mine/mine':'/pages/family/family';assert.deepEqual(calls,mode==='stack'?['back']:['failure','throw'].includes(mode)?['back',home]:mode==='fallback-failure'&&file!=='family.vue'?[home,'/pages/mine/mine']:[home]);
 }
}
console.log('PASS family root/detail/invitation return: direct entry, original stack and failures recover without invite/share/relation writes');
