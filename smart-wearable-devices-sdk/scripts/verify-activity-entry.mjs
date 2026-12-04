import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';
import ts from 'typescript';
import { transform } from 'esbuild';
async function production(file, variable, dependencies, prefix = '', result = 'return fn;') {
  const source = readFileSync(file, 'utf8').split('<script setup lang="ts">')[1].split('</script>')[0];
  const ast = ts.createSourceFile(file, source, ts.ScriptTarget.Latest, true);
  let body;
  for (const item of ast.statements) if (ts.isVariableStatement(item)) {
    for (const declaration of item.declarationList.declarations) if (declaration.name.getText(ast) === variable) body = declaration.initializer.getText(ast);
  }
  assert.ok(body, `Execute actual production ${variable}`);
  const compiled = await transform(`const fn=${body};`, { loader: 'ts', target: 'es2022' });
  return new Function(...Object.keys(dependencies), `${prefix}${compiled.code}; ${result}`)(...Object.values(dependencies));
}
const parent = 'src/homeDetail/exercise/exercise.vue';
const userStore = { token: 'a' };
let release;
const queries = await production(parent, 'queryActivityPage', {
  userStore, pageLive: true,
  ringBleBridge: { queryHistoryPage: async () => new Promise(resolve => { release = resolve; }) },
  formatLocalDate: () => '2026-11-05'
}, 'let activityRequest=1;', 'return {fn, advance:()=>{activityRequest++;}};');
// This function captures its request and owner before awaiting the real bridge.
const pending = queries.fn('motion-overview', new Date(), () => {});
userStore.token = 'b'; release({ step: 800 });
assert.equal(await pending, undefined, 'Old account response must not populate activity');
userStore.token = 'a';
const oldDay = queries.fn('motion-overview', new Date(), () => {});
queries.advance(); release({ step: 999 });
assert.equal(await oldDay, undefined, 'Old date response must not populate the newly selected day');
const currentDay = queries.fn('motion-overview', new Date(), () => {});
release({ step: 123 });
assert.deepEqual(await currentDay, { step: 123 });
const ref = value => ({ value });
const draft = ref('6000'), dirty = ref(false), busy = ref(false);
const syncDraft = await production('src/appearance/V13Activity.vue', 'syncGoalDraft', {
  goalDraft: draft, goalDirty: dirty, saving: busy
});
syncDraft(7000); assert.equal(draft.value, '7000');
dirty.value = true; draft.value = '';
syncDraft(8000); assert.equal(draft.value, '', 'Refreshing a goal must preserve even an intentionally emptied draft');
draft.value = '4321'; syncDraft(9000); assert.equal(draft.value, '4321');
dirty.value = false; busy.value = true; syncDraft(9000); assert.equal(draft.value, '4321');
for (const mode of ['valid', 'invalid', 'failure', 'account-changed', 'identity-changed', 'missing-receipt', 'false-receipt', 'malformed-receipt', 'listener-failure']) {
  const user = { token: 'a', userInfo:{id:4} }, goalDraft = ref(mode === 'invalid' ? '1.5' : '4321');
  const saving = ref(false), goalStatus = ref('');
  const goalDirty = ref(true);
  const writes = [], events = [];
  const save = await production('src/appearance/V13Activity.vue', 'saveGoal', {
    user, goalDraft, goalDirty, saving, goalStatus, live: true, USER_GOAL_UPDATED_EVENT: 'goals',
    updateGoalInfo: async value => { writes.push(value); if (mode === 'failure') throw Error('offline'); if (mode === 'account-changed') user.token = 'b'; if(mode==='identity-changed')user.userInfo.id=5; return mode==='missing-receipt'?undefined:mode==='false-receipt'?false:mode==='malformed-receipt'?{}:true; },
    uni: { $emit: (...value) => { events.push(value); if(mode==='listener-failure')throw Error('listener unavailable'); } }
  });
  await save();
  assert.equal(saving.value, false);
  if (mode === 'invalid') assert.equal(writes.length, 0);
  else assert.deepEqual(writes, [{ step: 4321 }], 'Only explicit step goal is updated');
  assert.equal(events.length, ['valid','listener-failure'].includes(mode) ? 1 : 0);
  assert.equal(goalDirty.value, !['valid','listener-failure'].includes(mode), 'Only an acknowledged save clears the edited draft flag');
  if(mode==='listener-failure'){assert.match(goalStatus.value,/已保存/);assert.match(goalStatus.value,/尚未刷新/);assert.ok(!goalStatus.value.includes('未确认'));}
  if (['failure','missing-receipt','false-receipt','malformed-receipt'].includes(mode)) { assert.equal(goalDraft.value, '4321'); assert.match(goalStatus.value, /未确认/); }
}
const sleepGoalMinutes = ref(480);
const sleepUpdate = await production('src/homeDetail/sleepPage/sleepPage.vue', 'onSleepGoalUpdated', {
  sleepGoalMinutes, getSleepGoalMinutes: payload => payload?.sleep ? payload.sleep * 60 : null
}, 'let goalLoadId=0;');
sleepUpdate({ step: 4321 });
assert.equal(sleepGoalMinutes.value, 480, 'Step-only change must preserve sleep goal');
sleepUpdate({ sleep: 7 });
assert.equal(sleepGoalMinutes.value, 420);
console.log('PASS production activity: account isolation, partial goal update, invalid input, failure retention and late-account save guards');

const preferences=(await transform(readFileSync('src/appearance/preferences.ts','utf8'),{loader:'ts',format:'cjs'})).code,helper={exports:{}};new Function('module','exports',preferences)(helper,helper.exports);
for(const value of [0,123,'456',1.5,'1.5',Number.MAX_SAFE_INTEGER+1,null,{},false]){
 const props={overview:{step:value},goal:{step:value}},deps={props,optionalNumber:helper.exports.optionalNumber,computed:fn=>({get value(){return fn();}})};
 const actualSteps=(await production('src/appearance/V13Activity.vue','steps',deps)).value,target=(await production('src/appearance/V13Activity.vue','target',deps)).value;const parsed=helper.exports.optionalNumber(value),valid=parsed!=null&&Number.isSafeInteger(parsed);
 assert.equal(actualSteps,valid?parsed:null);assert.equal(target,valid&&parsed>0?parsed:null);
}
for(const value of [0,30,30.5,1440,1441,{},false]){const deps={props:{overview:{motionTime:value}},optionalNumber:helper.exports.optionalNumber,computed:fn=>({get value(){return fn();}})};assert.equal((await production('src/appearance/V13Activity.vue','activityMinutes',deps)).value,typeof value==='number'&&value<=1440?value:null);}
console.log('PASS actual activity computed values: safe integer steps/targets only, real zero kept, impossible daily minutes withheld');
