import assert from 'node:assert/strict';import fs from 'node:fs';import {transform} from 'esbuild';
const source=fs.readFileSync('src/pagesA/mines/v2Center.vue','utf8'),start=source.indexOf('function back(){'),end=source.indexOf('\nonBackPress',start),code=(await transform(source.slice(start,end),{loader:'ts'})).code;
for(const mode of ['inner','direct','stack','failure','exception']){
 const calls=[],d={innerBack:()=>mode==='inner',getCurrentPages:()=>Array(mode==='direct'?1:2),uni:{switchTab:options=>calls.push(options.url),navigateBack:options=>{calls.push('back');if(mode==='failure')options.fail();if(mode==='exception')throw Error('navigation');}}};
 new Function(...Object.keys(d),code+';back();')(...Object.values(d));assert.deepEqual(calls,mode==='inner'?[]:mode==='direct'?['/pages/mine/mine']:['failure','exception'].includes(mode)?['back','/pages/mine/mine']:['back']);
}
console.log('PASS center back: inner stage preserved, direct entry returns Mine, existing stack back and failed/thrown navigation recover');
