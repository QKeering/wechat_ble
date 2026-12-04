import assert from 'node:assert/strict';
import fs from 'node:fs';
const source=fs.readFileSync('src/pagesA/mines/display.vue','utf8');const a=source.indexOf('function back(){'),b=source.indexOf('\n</script>',a);assert.ok(a>0&&b>a);
for(const previous of ['pagesA/mines/appearance','pagesA/mines/v2Center',null])for(const failed of [false,true]){
 const calls=[];const uni={navigateBack:o=>{calls.push('back');if(failed)o.fail();},redirectTo:o=>calls.push(o.url)};
 new Function('uni','getCurrentPages',source.slice(a,b)+';back();')(uni,()=>previous?[{route:previous},{route:'pagesA/mines/display'}]:[{route:'pagesA/mines/display'}]);
 assert.deepEqual(calls,previous==='pagesA/mines/appearance'?(failed?['back','/pagesA/mines/appearance']:['back']):['/pagesA/mines/appearance']);
}
assert.ok(source.includes('<V13Header title="显示设置" back :back-action="back"/>'));
console.log('PASS actual display return: existing appearance instance preserved, unrelated/direct/failed-back entries return to P061 without saving preferences');
