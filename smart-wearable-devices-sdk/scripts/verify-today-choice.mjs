import assert from 'node:assert/strict';
import fs from 'node:fs';
import ts from 'typescript';
import {transform} from 'esbuild';
const source=fs.readFileSync('src/appearance/V13Today.vue','utf8').split('<script setup lang="ts">')[1].split('</script>')[0];
const ast=ts.createSourceFile('today.ts',source,ts.ScriptTarget.Latest,true);
const all=ast.statements.filter(ts.isVariableStatement).flatMap(n=>[...n.declarationList.declarations]);
const code=(await transform(['recordFeeling','chooseStep'].map(name=>'const '+all.find(n=>n.name.getText(ast)===name).getText(ast)+';').join('\n'),{loader:'ts'})).code;
for(const mode of ['saved','write-failed','logged-out','unread']){
 const records={value:[]},saved={value:''},panel={value:'next'},events=[],writes=[];
 const uni={navigateTo:()=>events.push('login'),setStorageSync:(key,value)=>{if(mode==='write-failed')throw Error('storage unavailable');writes.push(value);},getStorageSync:()=>writes.at(-1)};
 const choose=new Function('feelingsReady','storageKey','feeling','today','records','saved','panel','uni','saveFeelingRecord','readFeelingRecords','emit',code+';return chooseStep;')({value:mode!=='unread'},{value:mode==='logged-out'?'':'qa'},{value:'还好'},{value:'2026-11-05'},records,saved,panel,uni,(old,date,feeling,nextStep)=>[{date,feeling,nextStep}],value=>value,event=>events.push(event));
 choose('暂不安排');
 assert.equal(panel.value,mode==='saved'?'today':'next');
 if(mode==='saved'){assert.equal(writes[0][0].feeling,'还好');assert.equal(writes[0][0].nextStep,'暂不安排');assert.deepEqual(events,[]);}
 if(mode==='write-failed'){assert.equal(writes.length,0);assert.match(saved.value,/失败/);}
 if(mode==='unread'){assert.equal(writes.length,0);assert.match(saved.value,/重新读取/);}
 if(mode==='logged-out'){assert.deepEqual(events,['login']);assert.equal(writes.length,0);}
}
console.log('PASS actual Today observation choice: preserve feeling, save before returning, storage failure/login do not dismiss task; no plan or AI request');

const helper=(await transform(fs.readFileSync('src/appearance/feelingRecord.ts','utf8'),{loader:'ts',format:'cjs'})).code,mod={exports:{}};new Function('module','exports',helper)(mod,mod.exports);
const restoreNode=all.find(n=>n.name.getText(ast)==='restore'),restoreCode=(await transform('const '+restoreNode.getText(ast)+';',{loader:'ts'})).code;
const row={date:'2026-11-05',feeling:'还好',nextStep:'',version:1,updatedAt:'2026-11-05T00:00:00Z'};
for(const [raw,ok] of [[null,true],['',true],[[],true],[[row],true],[{},false],[[row,null],false],[[row,row],false],[[{...row,date:'2026-02-30'}],false]]){const d={today:{value:''},records:{value:[row]},saved:{value:''},feelingsReady:{value:false},storageKey:{value:'qa'},localDate:()=> '2026-11-05',readFeelingRecords:mod.exports.readFeelingRecords,uni:{getStorageSync:()=>raw}};new Function(...Object.keys(d),restoreCode+';return restore;')(...Object.values(d))();assert.equal(d.feelingsReady.value,ok);if(!ok){assert.deepEqual(d.records.value,[]);assert.match(d.saved.value,/原记录未修改/);}}
console.log('PASS actual Today restore: corrupt/partial/duplicate local records block replacement; missing/explicit empty and valid records accepted');
