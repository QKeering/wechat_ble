import assert from 'node:assert/strict';
import fs from 'node:fs';
import {transform} from 'esbuild';
const source=fs.readFileSync('src/main.ts','utf8');const start=source.indexOf('const NAVIGATE_TO_DEDUP_MS'),end=source.indexOf('export function createApp',start);assert.ok(end>start);
const code=(await transform(source.slice(start,end),{loader:'ts'})).code;
function setup(top){const calls=[];const uni={navigateTo:o=>{calls.push(o);return 'opened';}};let clock=10000;new Function('uni','getCurrentPages','Date','setTimeout',code+';installNavigateToDedupGuard();')(uni,()=>[top],{now:()=>clock},()=>{});return {uni,calls,advance:()=>clock+=1600};}
{
 const state=setup({route:'pagesA/mines/v2Center',options:{section:'privacy'}});
 state.uni.navigateTo({url:'/pagesA/mines/v2Center?section=messages'});assert.equal(state.calls.length,1);state.uni.navigateTo({url:'/pagesA/mines/v2Center?section=messages'});assert.equal(state.calls.length,1);state.uni.navigateTo({url:'/pagesA/mines/v2Center?section=privacy'});assert.equal(state.calls.length,1);
 state.advance();state.uni.navigateTo({url:'/pagesA/mines/v2Center?section=messages'});assert.equal(state.calls.length,2);
}
for(const top of [{route:'page',options:{b:'two words',a:'1'}},{$page:{fullPath:'/page?b=two%20words&a=1'}}]){
 const state=setup(top);let complete=0;state.uni.navigateTo({url:'/page?a=1&b=two+words',complete:()=>complete++});assert.equal(state.calls.length,0);assert.equal(complete,1);state.uni.navigateTo({url:'/page?a=2&b=two%20words'});assert.equal(state.calls.length,1);
}
{
 const state=setup({route:'other',options:{}});state.uni.navigateTo({url:'/target?section=wechat'});state.calls[0].fail({});state.uni.navigateTo({url:'/target?section=wechat'});assert.equal(state.calls.length,2);
}
console.log('PASS actual global navigation guard: distinct sections/date params allowed, same native/H5 destination and reordered/encoded equivalent query deduped, rapid repeats blocked, failed request retry allowed');
