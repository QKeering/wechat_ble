import assert from 'node:assert/strict';
import fs from 'node:fs';
const source=fs.readFileSync('src/pagesA/mines/v2Center.vue','utf8');
const start=source.indexOf('function back()');const end=source.indexOf('\nonBackPress',start);assert.ok(start>0&&end>start);
for(const inner of [true,false])for(const failed of [true,false]){
 const calls=[];const uni={navigateBack:options=>{calls.push('back');if(failed)options.fail();},switchTab:value=>calls.push(value.url)};
 new Function('getCurrentPages','innerBack','uni',source.slice(start,end)+';return back;')(()=>[{},{}],()=>inner,uni)();
 assert.deepEqual(calls,inner?[]:failed?['back','/pages/mine/mine']:['back']);
}
console.log('PASS actual shared center return: inner report stage wins; stack return preserves origin; failed direct-entry back falls to My tab');
