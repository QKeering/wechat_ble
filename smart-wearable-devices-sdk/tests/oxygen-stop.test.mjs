import fs from 'node:fs';import ts from 'typescript';import assert from 'node:assert/strict';
const code=ts.transpileModule(fs.readFileSync('src/utils/stopLegacyBloodOxygen.ts','utf8'),{compilerOptions:{module:99}}).outputText;
const {stopLegacyBloodOxygen}=await import('data:text/javascript;base64,'+Buffer.from(code).toString('base64'));
let listener,removed=0,frame;
const sdk={subscribeRawNotifications:f=>(listener=f,()=>removed++),sendBytes:async f=>{frame=f;listener({protocol:'legacy',deviceId:'wrong',raw:f});listener({protocol:'legacy',deviceId:'D7',raw:f});}};
await stopLegacyBloodOxygen(sdk,'D7',100);assert.equal(frame.length,4);assert.equal(frame[2],0x32);assert.equal(frame[3],6);assert.equal(removed,1);
await assert.rejects(stopLegacyBloodOxygen({...sdk,sendBytes:async()=>{}},'D7',5),/未获设备确认/);
await assert.rejects(stopLegacyBloodOxygen({...sdk,sendBytes:async()=>{throw Error('fail')}},'D7',100),/发送失败/);
console.log('PASS exact frame, device-correlated echo, timeout, write failure, cleanup');
