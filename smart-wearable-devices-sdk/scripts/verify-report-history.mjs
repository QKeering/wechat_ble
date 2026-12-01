import assert from 'node:assert/strict';
import fs from 'node:fs';
import {transform} from 'esbuild';
const code=(await transform(fs.readFileSync('src/pagesA/mines/components/reportHistory.ts','utf8'),{loader:'ts',format:'esm'})).code;
const {reportDate,reportHistory}=await import('data:text/javascript;base64,'+Buffer.from(code).toString('base64'));
const a={id:'a',declared:{projectName:'A',sampledAt:'2026-11-01T18:00:00Z',timezone:'+08:00'}},b={id:'b',declared:{projectName:'B',sampledAt:'2026-11-01T08:00:00Z',timezone:'UTC'}},c={id:'c',declared:{projectName:'A',sampledAt:'unknown',timezone:''}};
assert.equal(reportDate(a),'2026-11-02');assert.equal(reportDate(b),'2026-11-01');assert.equal(reportDate(c),'');
const all=[a,b,c],filter={project:'A',from:'2026-11-02',to:'2026-11-02'};
assert.deepEqual(reportHistory(all,filter).items,[a]);assert.equal(reportHistory(all,filter).unknownDates,1);
assert.equal(reportHistory(all,{project:'A',from:'',to:''}).items.length,2);
assert.ok(reportHistory(all,{project:'',from:'2026-11-03',to:'2026-11-01'}).error);
assert.deepEqual(reportHistory(all,{project:'B',from:'2026-11-02',to:''}).items,[]);
console.log('PASS report history: original-offset date boundaries, project/date filters, unknown dates and invalid range; no numeric transformation');

const ts=(await import('typescript')).default;
const component=fs.readFileSync('src/pagesA/mines/components/V2ReportHistory.vue','utf8').split('<script setup lang="ts">')[1].split('</script>')[0];
const ast=ts.createSourceFile('history.ts',component,ts.ScriptTarget.Latest,true),projects=ast.statements.filter(ts.isVariableStatement).flatMap(n=>[...n.declarationList.declarations]).find(n=>n.name.getText(ast)==='projects');assert.ok(projects);
const compiled=(await transform('const projects='+projects.initializer.getText(ast),{loader:'ts'})).code;
const props={items:[b],filter:{project:'A',from:'',to:''}},choices=new Function('props','computed',compiled+';return projects;')(props,fn=>({get value(){return fn();}}));
assert.deepEqual(choices.value,['全部项目','A','B'],'Selected project remains visible when refreshed page does not include it');
props.items=[a,a];assert.deepEqual(choices.value,['全部项目','A'],'Selected project is not duplicated');
console.log('PASS actual history selector retains selected project across refreshed pages without duplicate options');

const filterDecl=ast.statements.filter(ts.isVariableStatement).flatMap(n=>[...n.declarationList.declarations]).find(n=>n.name.getText(ast)==='filtersOpen');
const filterCode=(await transform('const filtersOpen='+filterDecl.initializer.getText(ast),{loader:'ts'})).code;
for(const chosen of [false,true]){const opened=new Function('props','ref',filterCode+';return filtersOpen;')({filter:{project:chosen?'A':'',from:'',to:''}},value=>({value}));assert.equal(opened.value,chosen);}
console.log('PASS actual history filter initial state expands retained criteria and keeps unfiltered view compact');

for(const sampledAt of ['2026-11-01T08:00:00','2026-02-30T08:00:00Z','2026-11-01','2026-11-01T25:00:00Z']){const record={declared:{projectName:'A',sampledAt,timezone:'UTC'}};assert.equal(reportDate(record),'');const filtered=reportHistory([record],{project:'',from:'2026-01-01',to:'2026-12-31'});assert.deepEqual(filtered.items,[]);assert.equal(filtered.unknownDates,1);assert.equal(reportHistory([record],{project:'',from:'',to:''}).items.length,1);}
console.log('PASS ambiguous or impossible report dates stay unknown, excluded from date ranges and retained in unfiltered history');
