import {stripTypeScriptTypes} from 'node:module';import assert from 'node:assert/strict';import fs from 'node:fs';
const source=fs.readFileSync('src/pagesA/mines/components/V2AgeCapability.vue','utf8');
const a=source.indexOf('function returnToReports(){'),b=source.indexOf('\n</script>',a);assert.ok(a>0&&b>a);
for(const mode of ['reports','other-section','direct','back-fails']){
 const pages=mode==='direct'?[{route:'pagesA/mines/v2Center',options:{section:'age'}}]:[{route:'pagesA/mines/v2Center',options:{section:mode==='other-section'?'privacy':'reports'}},{route:'pagesA/mines/v2Center',options:{section:'age'}}];
 const calls=[];const go=url=>calls.push(['open',url]);const uni={navigateBack:options=>{calls.push(['back']);if(mode==='back-fails')options.fail();}};
 new Function('getCurrentPages','uni','go',stripTypeScriptTypes(source.slice(a,b),{mode:'transform'})+';returnToReports();')(()=>pages,uni,go);
 const open=['open','/pagesA/mines/v2Center?section=reports'];assert.deepEqual(calls,mode==='reports'?[['back']]:mode==='back-fails'?[['back'],open]:[open]);
}
console.log('PASS actual age boundary return: preserve preceding report page; unrelated/direct entry opens report route; navigation failure has explicit fallback');

for(const mode of ['stack-throws','navigation-throws']){const calls=[];new Function('getCurrentPages','uni','go',stripTypeScriptTypes(source.slice(a,b),{mode:'transform'})+';returnToReports();')(()=>{if(mode==='stack-throws')throw Error();return [{route:'pagesA/mines/v2Center',options:{section:'reports'}},{}];},{navigateBack:()=>{throw Error();}},url=>calls.push(url));assert.deepEqual(calls,['/pagesA/mines/v2Center?section=reports']);}
console.log('PASS age return throws recover to reports without borrowing an unrelated page');
