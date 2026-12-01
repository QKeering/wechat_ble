import assert from 'node:assert/strict';
import fs from 'node:fs';
import ts from 'typescript';
import {transform} from 'esbuild';
const source=fs.readFileSync('src/appearance/V13Body.vue','utf8').split('<script setup lang="ts">')[1].split('</script>')[0];
const ast=ts.createSourceFile('body.ts',source,ts.ScriptTarget.Latest,true);
const d=ast.statements.filter(ts.isVariableStatement).flatMap(n=>[...n.declarationList.declarations]).find(n=>n.name.getText(ast)==='noRecords');
const code=(await transform('const result='+d.initializer.getText(ast),{loader:'ts'})).code;
const run=new Function('loading','error','failed','sleepMinutes','measurements','activity','optionalNumber','computed','sleepNeedsReview','activitySteps','activityMinutes',code+';return result.value;');
const computed=fn=>({get value(){return fn();}}),optionalNumber=v=>v===undefined||v===null?null:Number(v);
function check(overrides={}){const s={loading:false,error:'',failed:{},sleep:null,metrics:[],activity:{},...overrides};return run({value:s.loading},{value:s.error},{value:s.failed},{value:s.sleep},{value:s.metrics},{value:s.activity},optionalNumber,computed,{value:!!s.review},{value:Number.isSafeInteger(s.activity.step)&&s.activity.step>=0?s.activity.step:null},{value:typeof s.activity.motionTime==='number'&&s.activity.motionTime>=0&&s.activity.motionTime<=1440?s.activity.motionTime:null});}
assert.equal(check(),true);
for(const state of [{loading:true},{error:'offline'},{failed:{sleep:true}},{failed:{vital:true}},{failed:{activity:true}},{review:true},{sleep:60},{metrics:[{value:36}]},{activity:{step:0}},{activity:{motionTime:20}}])assert.equal(check(state),false);
console.log('PASS actual no-record branch: absent records only; loading, failed reads, valid sleep/vitals and recorded zero steps are distinct');
