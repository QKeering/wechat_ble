import assert from 'node:assert/strict';
import fs from 'node:fs';
import ts from 'typescript';
import {transform} from 'esbuild';
const source=fs.readFileSync('src/pagesA/mines/components/V2ReportRecords.vue','utf8').split('<script setup lang="ts">')[1].split('</script>')[0];
const ast=ts.createSourceFile('report.ts',source,ts.ScriptTarget.Latest,true);
async function actual(name,d){const n=ast.statements.find(n=>ts.isFunctionDeclaration(n)&&n.name?.text===name);const code=(await transform(n.getText(ast),{loader:'ts',target:'es2022'})).code;return new Function(...Object.keys(d),code+';return '+name)(...Object.values(d));}
const ref=value=>({value});
for(const [at,valid] of [['2026-02-30T08:00:00+08:00',false],['2026-11-01T08:00:00+14:01',false],['2099-11-01T08:00:00+08:00',false],['2026-11-01T08:00:00+08:00',true]]){
 const d={busy:ref(false),pending:ref(null),fields:[{key:'sampledAt'}],form:{sampledAt:at},message:ref(''),stage:ref('edit')};(await actual('preview',d))();assert.equal(d.stage.value,valid?'preview':'edit');
}
let calls=0,finish;const d={busy:ref(false),stage:ref('preview'),pending:ref(null),fields:[{key:'sampledAt'},{key:'result'}],form:{sampledAt:'2026-11-01T08:00:00+08:00',result:'original result'},generation:0,owner:()=> 'local-owner',message:ref(''),selected:ref(null),items:ref([]),reportRequest:async(path,body)=>{calls++;return new Promise((resolve,reject)=>finish={resolve,reject,body});}};
const save=await actual('save',d);const first=save();await save();assert.equal(calls,1);finish.reject(Error('timeout'));await first;assert.equal(d.form.result,'original result');const frozen={...d.pending.value};assert.ok(frozen.operationKey);const retry=save();assert.deepEqual(finish.body,frozen);finish.resolve({id:'qa',version:1,declared:frozen});await retry;assert.equal(d.pending.value,null);assert.equal(d.stage.value,'detail');assert.equal(d.items.value.length,1);
console.log('PASS actual basic report: calendar/timezone/future validation, single-flight, unknown-result frozen retry, success detail and no input loss');

const draftCode=(await transform(fs.readFileSync('src/pagesA/mines/components/reportDraft.ts','utf8'),{loader:'ts',format:'esm'})).code;
const {readReportDraft,keepReportDraft}=await import('data:text/javascript;base64,'+Buffer.from(draftCode).toString('base64'));
readReportDraft('A');keepReportDraft('A',{form:{result:'unsaved'},pending:{operationKey:'same-request'}});assert.equal(readReportDraft('A').form.result,'unsaved');assert.equal(readReportDraft('B'),null);keepReportDraft('A',{form:{result:'late old account'}});assert.equal(readReportDraft('B'),null);
console.log('PASS report draft: same-session input and frozen request restored, switched-account and late old-account writes isolated');

for(const failure of [false,true]){
 const previous={id:'old',version:1};let readCalls=0;
 const p={busy:ref(false),hasMore:ref(true),nextCursor:ref('time~id'),generation:0,owner:()=> 'A',ready:ref(true),message:ref(''),items:ref([previous]),paginationKnown:ref(true),total:ref(2),reportRequest:async path=>{readCalls++;assert.equal(path,'?cursor=time~id');if(failure)throw Error('offline');return {items:[{id:'old',version:2},{id:'older',version:1}],hasMore:false,nextCursor:null,total:2};}};
 await (await actual('fetchPage',p))(true);assert.equal(readCalls,1);assert.equal(p.busy.value,false);assert.equal(p.ready.value,true);
 if(failure){assert.deepEqual(p.items.value,[previous]);assert.equal(p.nextCursor.value,'time~id');assert.equal(p.hasMore.value,true);}
 else{assert.equal(p.items.value.length,2);assert.equal(p.items.value[0].version,2);assert.equal(p.hasMore.value,false);assert.equal(p.nextCursor.value,'');}
}
console.log('PASS actual report pagination: cursor request, deduplication, final-page marker and failed read retains earlier records and retry position');

for(const mode of ['missing-cursor','blank-cursor','same-cursor','refresh-failed']){
 const previous={id:'retained',version:1};const p={busy:ref(false),hasMore:ref(true),nextCursor:ref('prior-cursor'),generation:0,owner:()=> 'A',ready:ref(true),message:ref(''),items:ref([previous]),paginationKnown:ref(true),total:ref(9),reportRequest:async()=>{if(mode==='refresh-failed')throw Error('offline');return {items:[{id:'must-not-merge',version:1}],hasMore:true,nextCursor:mode==='same-cursor'?'prior-cursor':mode==='blank-cursor'?' ':null,total:9};}};
 await (await actual('fetchPage',p))(mode!=='refresh-failed');assert.deepEqual(p.items.value,[previous],'Unusable page must not replace or merge results');assert.equal(p.hasMore.value,true);assert.equal(p.nextCursor.value,'prior-cursor');assert.ok(p.message.value);assert.equal(p.busy.value,false);
 if(mode==='refresh-failed'){assert.equal(p.ready.value,false);assert.equal(p.paginationKnown.value,false,'Failed refresh cannot retain old complete-list claim');}
}
console.log('PASS pagination gaps: missing/blank/replayed cursor rejected before merge, retry cursor preserved, failed refresh does not claim completeness');

for(const more of [true,false])for(const version of [1,2,3]){
 const old={id:'old',version:2,withdrawn:true},incoming={id:'old',version,withdrawn:false};const p={busy:ref(false),hasMore:ref(true),nextCursor:ref('older'),generation:0,owner:()=> 'A',ready:ref(true),message:ref(''),items:ref([old]),paginationKnown:ref(true),total:ref(1),reportRequest:async()=>({items:[incoming],hasMore:false,nextCursor:null,total:1})};
 await (await actual('fetchPage',p))(more);assert.equal(p.items.value[0],version>2?incoming:old);
}
console.log('PASS actual Mini report page/refresh keeps newer acknowledged revision and withdrawal against late older/equal-version rows');
