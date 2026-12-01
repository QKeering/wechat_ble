import assert from 'node:assert/strict';
import fs from 'node:fs';
import {transform} from 'esbuild';
const code=(await transform(fs.readFileSync('src/pagesA/mines/components/syncStatus.ts','utf8'),{loader:'ts',format:'esm'})).code;
const {syncStatus}=await import('data:text/javascript;base64,'+Buffer.from(code).toString('base64'));
assert.deepEqual(syncStatus(false,true,'failed','success'),{failed:false,connection:'尚未核对当前设备',reading:'尚未确认',uploading:'尚未确认'});
assert.equal(syncStatus(true,true,'pending','idle').reading,'正在读取');
assert.equal(syncStatus(true,false,'completed','uploading').uploading,'正在上传');
const done=syncStatus(true,true,'completed','success');assert.equal(done.failed,false);assert.ok(done.uploading.includes('云端处理待核对'));
assert.equal(syncStatus(true,true,'filtered','idle').reading,'本次范围没有返回记录');
assert.equal(syncStatus(true,true,'failed','idle').failed,true);assert.equal(syncStatus(true,true,'completed','failed').failed,true);
assert.equal(syncStatus(true,false,undefined,'idle').connection,'当前未连接');assert.equal(syncStatus(true,true,undefined,'idle').reading,'尚未确认');
console.log('PASS sync stages: mismatched identity stays unknown, reading/uploading/failure distinguished, local completion never claims cloud completion');

for(const value of [undefined,null,'false','true',0,1,{}])assert.equal(syncStatus(true,value,undefined,'idle').connection,'连接状态尚未确认');
console.log('PASS unknown connection values do not become connected/disconnected through truthiness');

for(const history of [['pending'],['failed'],{},true,0]){const state=syncStatus(true,true,history,'idle');assert.equal(state.reading,'尚未确认');assert.equal(state.failed,false);}
console.log('PASS malformed history values cannot stringify into active or failed sync stages');
