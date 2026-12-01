import assert from 'node:assert/strict';import fs from 'node:fs';import {transform} from 'esbuild';
const s=fs.readFileSync('src/pages/family/familyCollaborate.vue','utf8'),code=(await transform(s.slice(s.indexOf('const fetchData ='),s.indexOf('watch(owner,')),{loader:'ts'})).code;
const c=(await transform(fs.readFileSync('src/pages/family/familyContract.ts','utf8'),{loader:'ts',format:'esm'})).code,{validFamilyRows}=await import('data:text/javascript;base64,'+Buffer.from(c).toString('base64'));
function setup(overrides={}){const ref=value=>({value}),d={user:{token:'a'},owner:()=>d.user.token,loading:ref(false),ready:ref(true),message:ref(''),groups:ref([{id:9}]),requests:ref([{id:9}]),members:ref([{id:9}]),selectedMemberId:ref(9),validFamilyRows,getFamilyHome:async()=>({members:[{id:4,status:'active',relationId:7}]}),getFamilyGroups:async()=>[],getFamilyAssistRequests:async()=>[]};Object.assign(d,overrides);const run=new Function(...Object.keys(d),'let active=true,revision=0;'+code+';return fetchData;')(...Object.values(d));return {d,run};}
let f=setup();await f.run();assert.equal(f.d.ready.value,true);assert.equal(f.d.selectedMemberId.value,null);assert.equal(f.d.members.value[0].id,4);
f=setup();f.d.user.token='';await f.run();assert.equal(f.d.ready.value,false);assert.deepEqual(f.d.groups.value,[]);assert.match(f.d.message.value,/登录/);
f=setup({getFamilyGroups:async()=>null});await f.run();assert.equal(f.d.ready.value,false);assert.match(f.d.message.value,/完整/);
f=setup();
const task=f.run();f.d.user.token='b';await task;assert.equal(f.d.ready.value,false);assert.deepEqual(f.d.members.value,[]);
console.log('PASS collaboration reads: explicit selection, logged-out clearing, late previous-account results ignored');
