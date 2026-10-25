import fs from 'node:fs';
import vm from 'node:vm';
import assert from 'node:assert/strict';
import ts from 'typescript';
const source = fs.readFileSync('src/utils/l19PpgCapture.ts','utf8');
const sandbox = { exports: {} }; vm.runInNewContext(ts.transpileModule(source,{compilerOptions:{module:ts.ModuleKind.CommonJS}}).outputText,sandbox);
const { isRepeatedL19Notification: duplicate, decodeL19PpgFrame: decode }=sandbox.exports;
const packet=(seq,value)=>{const raw=Array(146).fill(0); raw[2]=0x32; raw[3]=1; raw[4]=seq; raw[5]=10; for(let i=0;i<10;i++){raw[6+i*14]=value; raw[10+i*14]=value;} return raw;};
const first=packet(0,1), next=packet(0,2);
assert.equal(duplicate({at:100,raw:first},100,first),true);
assert.equal(duplicate({at:100,raw:first},500,next),false);
assert.equal(duplicate({at:100,raw:first},500,first),false);
assert.equal(duplicate({at:100,raw:first},100,next),false);
let total=0, prev=null;
for(let i=0;i<300;i++){const raw=packet(0,i%200); const at=i*400; if(!duplicate(prev,at,raw)) total+=decode(raw).length; prev={at,raw};}
assert.equal(total,3000);
assert.equal(decode(packet(255,1)).length+decode(packet(0,2)).length,20);
console.log('L19 replay filtering: constant sequence continues 10→3000, wrap accepted, exact callback replay excluded.');
