import assert from 'node:assert/strict';import fs from 'node:fs';
const host=fs.readFileSync('src/homeDetail/sleepPage/sleepPage.vue','utf8');
const a=host.indexOf('const sleepRecordReturnLabel='),b=host.indexOf("\nimport { computed",a);assert.ok(a>0&&b>a);
for(const previous of ['pages/awareness/awareness','pages/health/health','pagesA/healths/sleepReview',null])for(const failed of [false,true]){
 const calls=[],pages=previous?[{route:previous},{route:'homeDetail/sleepPage/sleepPage'}]:[{route:'homeDetail/sleepPage/sleepPage'}];
 const uni={navigateBack:options=>{calls.push('back');if(failed)options.fail();},switchTab:options=>calls.push(options.url)};
 const api=new Function('getCurrentPages','uni',host.slice(a,b)+';return {sleepRecordReturnLabel,returnFromV13SleepRecord};')(()=>pages,uni);
 assert.equal(api.sleepRecordReturnLabel(),previous==='pages/awareness/awareness'?'回到这晚的解读':'返回刚才的记录');api.returnFromV13SleepRecord();assert.deepEqual(calls,failed?['back','/pages/health/health']:['back']);
}
const view=fs.readFileSync('src/appearance/V13SleepRecord.vue','utf8');
assert.ok(view.indexOf('v13-sleep-record__signals-title')<view.indexOf("emit('back')"));
assert.ok(view.indexOf("emit('back')")<view.indexOf("emit('review')"));
assert.ok(host.includes('@back="returnFromV13SleepRecord"'));
console.log('PASS actual sleep record return: context label, existing stack preserved, explicit body fallback; return and recent-night actions follow night signals');
