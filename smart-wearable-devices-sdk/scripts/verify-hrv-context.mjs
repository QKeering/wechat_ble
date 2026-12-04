import assert from 'node:assert/strict';
import fs from 'node:fs';
import ts from 'typescript';
import {transform} from 'esbuild';
const source=fs.readFileSync('src/homeDetail/vitalSigns/components/V2HrvContext.vue','utf8').split('<script setup lang="ts">')[1].split('</script>')[0];
const ast=ts.createSourceFile('hrv.ts',source,ts.ScriptTarget.Latest,true);
const item=ast.statements.filter(ts.isVariableStatement).flatMap(n=>[...n.declarationList.declarations]).find(n=>n.name.getText(ast)==='value');
const code=(await transform('const result='+item.initializer.getText(ast),{loader:'ts'})).code;
const read=new Function('props','computed',code+';return result.value;');
const computed=fn=>({get value(){return fn();}});
for(const [data,expected] of [[{newValue:36},36],[{newValue:'36.5'},36.5],[{newValue:36,displayMode:'proxy'},null],[{newValue:36,displayMode:'empty'},null],[{newValue:true},null],[{newValue:[36]},null],[{newValue:'abc36'},null],[{newValue:0},null],[{newValue:301},null],[{},null]])assert.equal(read({data},computed),expected);
console.log('PASS actual HRV context value: valid values retained, missing/proxy/empty/invalid values stay unknown; no baseline or prescription computed');
assert.equal(read({data:{newValue:36,baseValue:44,diffValue:0}},computed),36,'legacy baseValue does not replace actual value or become a personal reference');
const periodItem=ast.statements.filter(ts.isVariableStatement).flatMap(n=>[...n.declarationList.declarations]).find(n=>n.name.getText(ast)==='period');
const periodCode=(await transform('const result='+periodItem.initializer.getText(ast),{loader:'ts'})).code;
const period=new Function('props','computed',periodCode+';return result.value;');
assert.equal(period({data:{startDate:'2026-11-05',endDate:'2026-11-05'}},computed),'2026-11-05');
for(const data of [{startDate:'2026-02-30',endDate:'2026-03-01'},{startDate:'2026-11-05',endDate:'2026-11-04'},{}])assert.equal(period({data},computed),'记录日期尚未确认');
console.log('PASS actual record period: same day retained, invalid/reversed/missing dates unknown; no current-date fallback');

const vars=ast.statements.filter(ts.isVariableStatement).flatMap(n=>[...n.declarationList.declarations]);
const dateNode=vars.find(n=>n.name.getText(ast)==='recordDate');
const dateCode=(await transform('const recordDate='+dateNode.initializer.getText(ast),{loader:'ts'})).code;
const handlers=vars.filter(n=>['definitions','feelings'].includes(n.name.getText(ast))).map(n=>'const '+n.getText(ast)+';').join('\n');
const routeCode=(await transform(handlers,{loader:'ts'})).code;
const dateSource=fs.readFileSync('src/appearance/diaryDate.ts','utf8');const dateModule=await import('data:text/javascript;base64,'+Buffer.from((await transform(dateSource,{loader:'ts',format:'esm'})).code).toString('base64'));
for(const [data,day] of [[{startDate:'2026-11-04',endDate:'2026-11-04'},'2026-11-04'],[{startDate:'2026-11-01',endDate:'2026-11-05'},''],[{startDate:'2026-02-30',endDate:'2026-02-30'},''],[{startDate:'2026-11-06',endDate:'2026-11-06'},''],[{},'']]){
 const urls=[];const routes=new Function('props','computed','validDiaryDate','localDate','uni',dateCode+routeCode+';return {definitions,feelings};')({data},computed,dateModule.validDiaryDate,()=> '2026-11-05',{navigateTo:({url})=>urls.push(url)});
 routes.definitions();routes.feelings();assert.equal(urls.length,2);for(const url of urls)assert.equal(url.includes('&date='),!!day);if(day)assert.ok(urls.every(url=>url.endsWith('&date='+day)));
}
console.log('PASS HRV date handoff: only verified single-day records carry their date; range/missing/invalid/future dates do not imply a selected day');
