import assert from 'node:assert/strict';
import fs from 'node:fs';
import {transform} from 'esbuild';
const code=(await transform(fs.readFileSync('src/pages/login/returnAfterLogin.ts','utf8'),{loader:'ts',format:'cjs'})).code;
let pages=[],calls=[],failBack=false;
const uni={navigateBack:options=>{calls.push(['back',options.delta]);(failBack?options.fail:options.success)();},reLaunch:options=>{calls.push(['home',options.url]);options.success();}};
const module={exports:{}};new Function('uni','getCurrentPages','module','exports',code)(uni,()=>pages,module,module.exports);
const run=module.exports.returnAfterLogin;
for(const [routes,expected] of [
 [['pagesA/mines/weekReview','pages/login/login'],['back',1]],
 [['pagesA/mines/v2Center','pages/login/login','pages/login/login-mobile'],['back',2]],
 [['pages/login/login-mobile'],['home','/pages/awareness/awareness']],
 [[],['home','/pages/awareness/awareness']]
]){pages=routes.map(route=>({route}));calls=[];await run();assert.deepEqual(calls,[expected]);}
pages=[{route:'pagesA/mines/profile'},{route:'pages/login/login'}];calls=[];failBack=true;await run();assert.deepEqual(calls,[['back',1],['home','/pages/awareness/awareness']]);
console.log('PASS actual login return: preserve prior task, skip both login screens, direct-entry fallback and failed-back fallback; no action replay');
function createReturn(uni,getCurrentPages){const m={exports:{}};new Function('uni','getCurrentPages','module','exports',code)(uni,getCurrentPages,m,m.exports);return m.exports.returnAfterLogin;}
const stack=()=>[{route:'pagesA/mines/profile'},{route:'pages/login/login'}];
{
 let homes=0;const run=createReturn({navigateBack:()=>{throw Error('platform unavailable');},reLaunch:o=>{homes++;o.success();}},stack);await run();assert.equal(homes,1);
}
for(const failure of ['callback','throw']){
 const run=createReturn({navigateBack:o=>o.fail(),reLaunch:o=>{if(failure==='throw')throw Error('platform failure');o.fail({errMsg:'reLaunch:fail'});}},stack);
 await assert.rejects(run(),e=>e.loginApplied===true&&e.stage==='return'&&e.message.includes('账号已登录'));
}
{
 let back,home,homes=0,done=false;const run=createReturn({navigateBack:o=>back=o,reLaunch:o=>{homes++;home=o;}},stack);
 const flight=run().then(()=>done=true);back.fail();back.fail();back.success();await Promise.resolve();assert.equal(homes,1);assert.equal(done,false);home.success();await flight;assert.equal(done,true);
}
{
 let homes=0;await createReturn({reLaunch:o=>{homes++;o.success();}},()=>{throw Error('stack unavailable');})();assert.equal(homes,1);
}
const errors=(await transform(fs.readFileSync('src/utils/bleError.ts','utf8'),{loader:'ts',format:'esm'})).code;
const {formatBleErrorMessage}=await import('data:text/javascript;base64,'+Buffer.from(errors).toString('base64'));
assert.match(formatBleErrorMessage(new Error('账号已登录，但原页面暂未打开，请返回后重新进入'),'微信登录失败'),/账号已登录/);
console.log('PASS login return failure: synchronous platform errors, one fallback only, stale callback ignored, dual failure explicitly preserves authenticated status and survives UI formatter');
