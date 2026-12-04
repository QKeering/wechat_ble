import fs from 'node:fs';import vm from 'node:vm';import assert from 'node:assert/strict';
const s=fs.readFileSync('src/pagesA/mines/ppgCollection.vue','utf8');const code=s.slice(s.indexOf('let pageVisible = true;'),s.indexOf('const cleanup ='));
const calls=[];const ctx=vm.createContext({uni:{setKeepScreenOn:x=>calls.push(x)},state:{value:'collecting'},message:{value:''}});
vm.runInContext(code+'\nkeepScreen();restoreScreen();',ctx);assert.equal(calls[0].keepScreenOn,true);assert.equal(calls[1].keepScreenOn,false);calls[0].success();assert.equal(calls.at(-1).keepScreenOn,false);
vm.runInContext('keepScreen();',ctx);calls.at(-1).fail();assert(ctx.message.value.includes('无法保持亮屏'));
assert(s.includes("if (!pageVisible || state.value !== 'collecting') return;"));assert(s.includes("pageVisible = false; if (state.value === 'collecting') fail("));
console.log('PASS keep-screen lifecycle, late callback, API failure and background guard');
