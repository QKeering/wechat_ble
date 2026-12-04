import assert from 'node:assert/strict';
import fs from 'node:fs';
import ts from 'typescript';
import {transform} from 'esbuild';
const script=path=>fs.readFileSync(path,'utf8').split('<script setup lang="ts">')[1].split('</script>')[0];
const center=script('src/pagesA/mines/v2Center.vue'),ast=ts.createSourceFile('center.ts',center,ts.ScriptTarget.Latest,true);
const call=ast.statements.find(n=>ts.isExpressionStatement(n)&&ts.isCallExpression(n.expression)&&n.expression.expression.getText(ast)==='onLoad').expression;
const code=(await transform('const enter='+call.arguments[0].getText(ast)+';',{loader:'ts'})).code;
const module={exports:{}};new Function('module','exports',(await transform(fs.readFileSync('src/appearance/diaryDate.ts','utf8'),{loader:'ts',format:'cjs'})).code)(module,module.exports);
for(const [query,expected] of [[{section:'noRecords',selectedDate:'2026-10-22'},'2026-10-22'],[{section:'feelings',date:'2026-10-21',selectedDate:'2026-10-22'},'2026-10-21'],[{section:'noRecords',selectedDate:'2026-11-06'},'2026-11-05'],[{},'2026-11-05']]){
 const diaryDate={value:''};new Function('diaryDate','review','section','titles','diaryEntryDate','localDate',code+';return enter;')(diaryDate,{value:false},{value:''},{noRecords:'',feelings:'',help:''},module.exports.diaryEntryDate,()=> '2026-11-05')(query);assert.equal(diaryDate.value,expected);
}
const noRecords=script('src/pagesA/mines/components/V2NoRecords.vue'),viewAst=ts.createSourceFile('noRecords.ts',noRecords,ts.ScriptTarget.Latest,true);
const decl=viewAst.statements.filter(ts.isVariableStatement).flatMap(n=>[...n.declarationList.declarations]).find(n=>n.name.getText(viewAst)==='feelings');
const route=(await transform('const '+decl.getText(viewAst)+';',{loader:'ts'})).code;
for(const date of ['2026-10-22','']){let target;new Function('props','uni',route+';feelings();')({date},{navigateTo:({url})=>target=url});assert.equal(target,'/pagesA/mines/v2Center?section=feelings'+(date?'&date='+date:''));}
assert.ok(fs.readFileSync('src/pagesA/mines/v2Center.vue','utf8').includes('<V2NoRecords :date="diaryDate"/>'));
console.log('PASS actual center entry + no-record diary route: historical selection retained, explicit date precedence, invalid/future fallback and no automatic navigation');

const records=viewAst.statements.filter(ts.isVariableStatement).flatMap(n=>[...n.declarationList.declarations]).find(n=>n.name.getText(viewAst)==='records'),recordsCode=(await transform('const '+records.getText(viewAst)+';',{loader:'ts'})).code;
for(const fail of [false,true]){let switched=0,writes=[];const message={value:''};new Function('props','uni','message',recordsCode+';records();')({date:'2026-10-22'},{setStorageSync:(key,date)=>{if(fail)throw Error('unavailable');writes.push([key,date]);},getStorageSync:()=>writes.at(-1)?.[1],switchTab:()=>switched++},message);assert.equal(switched,fail?0:1);if(fail)assert.ok(message.value);else assert.deepEqual(writes,[['qkeer:v2-body-date','2026-10-22']]);}
console.log('PASS no-record history route persists selected date before switching; failed handoff stays on current page');

for(const mode of ['noop','read-error','navigation-error','navigation-fail']){let stored,switched=0;const message={value:''};const uni={setStorageSync:(_key,value)=>{if(mode!=='noop')stored=value;},getStorageSync:()=>{if(mode==='read-error')throw Error();return stored;},switchTab:options=>{switched++;if(mode==='navigation-error')throw Error();options.fail();}};new Function('props','uni','message',recordsCode+';records();')({date:'2026-10-22'},uni,message);assert.equal(switched,['noop','read-error'].includes(mode)?0:1);assert.ok(message.value);}
console.log('PASS actual history recovery: unconfirmed date never navigates; synchronous or callback navigation failure remains retryable');
