import assert from 'node:assert/strict';
import fs from 'node:fs';
import ts from 'typescript';
import {transform} from 'esbuild';
const src=fs.readFileSync('src/pagesA/mines/components/calendarIndex.ts','utf8'),ast=ts.createSourceFile('index.ts',src,ts.ScriptTarget.Latest,true),node=ast.statements.find(n=>ts.isFunctionDeclaration(n)&&n.name.text==='parseCalendarIndex');
const code=(await transform(node.getText(ast).replace('export function','function'),{loader:'ts'})).code;
const parse=new Function('validCalendarDate',code+';return parseCalendarIndex;')(s=>typeof s==='string'&&/^2026-10-(0[1-9]|[12]\d|3[01])$/.test(s));
const good={month:'2026-10',source:'cached_daily_summary',timezone:'Asia/Shanghai',items:[{date:'2026-10-02',state:'sleep_record'},{date:'2026-10-03',state:'not_indexed'}]};
assert.deepEqual(parse(good,'2026-10'),{'2026-10-02':'sleep_record','2026-10-03':'not_indexed'});
for(const value of [null,{}, {...good,month:'2026-11'},{...good,items:[{date:'2026-10-02',state:'no_sleep'}]},{...good,items:[good.items[0],good.items[0]]},{...good,items:[{date:'2026-11-02',state:'sleep_record'}]}])assert.throws(()=>parse(value,'2026-10'));
assert.deepEqual(parse({...good,items:[]},'2026-10'),{});
console.log('PASS actual calendar index parser: current cached-source month only, unknown/invalid/duplicate state rejected; absent dates remain unknown');

const page=fs.readFileSync('src/pagesA/mines/historyDate.vue','utf8').split('<script setup lang="ts">')[1].split('</script>')[0],pageAst=ts.createSourceFile('page.ts',page,ts.ScriptTarget.Latest,true),load=pageAst.statements.find(n=>ts.isFunctionDeclaration(n)&&n.name.text==='loadIndex');const loadCode=(await transform(load.getText(pageAst),{loader:'ts'})).code;
for(const mode of ['current','month-changed','owner-changed','failure']){
 let finish,identity='qa';const ref=value=>({value}),d={serial:0,live:true,owner:()=>identity,month:ref('2026-10'),recordIndex:ref({'old':'sleep_record'}),indexError:ref(''),indexBusy:ref(false),calendarIndex:()=>new Promise((resolve,reject)=>finish={resolve,reject})};
 const run=new Function(...Object.keys(d),loadCode+';return loadIndex;')(...Object.values(d));const flight=run();assert.deepEqual(d.recordIndex.value,{});if(mode==='month-changed')d.month.value='2026-09';if(mode==='owner-changed')identity='other';if(mode==='failure')finish.reject(Error('unavailable'));else finish.resolve({'2026-10-02':'sleep_record'});await flight;assert.deepEqual(d.recordIndex.value,mode==='current'?{'2026-10-02':'sleep_record'}:{});if(mode==='failure')assert.equal(d.indexError.value,'unavailable');
}
console.log('PASS actual calendar load: old index cleared, changed month/account result ignored, failure keeps unknown state');
