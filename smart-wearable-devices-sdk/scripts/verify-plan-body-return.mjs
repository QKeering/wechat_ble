import assert from 'node:assert/strict';
import fs from 'node:fs';
import ts from 'typescript';
import {transform} from 'esbuild';
const source=fs.readFileSync('src/appearance/V2SmallPlan.vue','utf8').split('<script setup lang="ts">')[1].split('</script>')[0],ast=ts.createSourceFile('plan.ts',source,ts.ScriptTarget.Latest,true);
const decl=ast.statements.filter(ts.isVariableStatement).flatMap(n=>[...n.declarationList.declarations]).find(n=>n.name.getText(ast)==='openNextRecords');
const code=(await transform('const '+decl.getText(ast)+';',{loader:'ts'})).code;
for(const blocked of ['none','busy','pending','not-ready','missing-date']){
 let route;const message={value:''},d={ready:{value:blocked!=='not-ready'},busy:{value:blocked==='busy'},pending:{value:blocked==='pending'?{}:null},nextRecordDate:{value:blocked==='missing-date'?null:'2026-10-22'},message,uni:{navigateTo:value=>route=value}};
 new Function(...Object.keys(d),code+';return openNextRecords;')(...Object.values(d))();assert.equal(!!route,blocked==='none');if(route){assert.equal(route.url,'/pagesA/mines/planBodyRecords?date=2026-10-22');route.fail();assert.ok(message.value.includes('反馈仍保留'));}
}
const page=fs.readFileSync('src/pagesA/mines/planBodyRecords.vue','utf8').split('<script setup lang="ts">')[1].split('</script>')[0].replace(/^import .*;\s*$/gm,'');
const compiled=(await transform(page,{loader:'ts'})).code;
for(const date of ['2026-10-22','invalid']){
 let onLoad,back;const validDiaryDate=value=>value==='2026-10-22';
 const view=new Function('ref','onLoad','validDiaryDate','localDate','useDisplayPreferences','uni','getCurrentPages',compiled+';return {date,error,back,noOrigin,openPlans};')(value=>({value}),fn=>onLoad=fn,validDiaryDate,()=> '2026-11-06',()=>({}),{navigateBack:options=>back=options},()=>[{},{}]);onLoad({date});assert.equal(view.date.value,date==='invalid'?'':date);view.back();back.fail();assert.ok(view.error.value.includes('没有提交或修改反馈'));
}
const pages=ts.parseConfigFileTextToJson('pages.json',fs.readFileSync('src/pages.json','utf8')).config;assert.ok(pages.subPackages.find(p=>p.root==='pagesA/mines').pages.some(p=>p.path==='planBodyRecords'));
console.log('PASS actual Mini full body record entry: stacked dated navigation, pending/read guards, failed navigation/back preserves feedback, valid page registration');

{
 let loadQuery,route,backCalls=0;
 const view=new Function('ref','onLoad','validDiaryDate','localDate','useDisplayPreferences','uni','getCurrentPages',compiled+';return {date,error,back,noOrigin,openPlans};')(value=>({value}),fn=>loadQuery=fn,()=>false,()=> '2026-11-06',()=>({}),{navigateBack:()=>backCalls++,navigateTo:options=>route=options},()=>[]);
 loadQuery({date:'invalid'});view.back();assert.equal(view.noOrigin.value,true);assert.equal(backCalls,0);assert.equal(route,undefined);assert.ok(view.error.value.includes('没有可返回的原反馈页面'));view.openPlans();assert.equal(route.url,'/pagesA/mines/v2Center?section=plans&review=1');
}
console.log('PASS no-origin body page return: explicit root-stack recovery choice, no silent back and no automatic feedback write/navigation');
