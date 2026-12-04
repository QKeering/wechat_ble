import assert from 'node:assert/strict';
import { build } from 'esbuild';
import { reactive, ref, effectScope } from 'vue';
const deferred = () => { let resolve; const promise = new Promise(done => { resolve = done; }); return { promise, resolve }; };
const tick = async () => { await Promise.resolve(); await Promise.resolve(); };
const user = reactive({ token: 'fixture-token-a', userInfo: { id: 'a' }, deviceInfo: {} });
globalThis.__stabilityUser = user;
let api = {};
globalThis.__stabilityApi = (name, ...args) => api[name](...args);
const storage = new Map();
globalThis.uni = { getStorageSync: key => storage.get(key), setStorageSync: (key, value) => storage.set(key, value) };
await build({
  stdin: { contents: "export {useBodyRecords,localDate} from './src/appearance/useBodyRecords';export {useSleepReview} from './src/appearance/useSleepReview';export {useHealthSummarySnapshot} from './src/appearance/useHealthSummarySnapshot';", resolveDir: process.cwd() },
  bundle: true, platform: 'node', format: 'esm', external: ['vue'], outfile: 'node_modules/.cache/v13-stability-check.mjs',
  plugins: [{ name: 'isolated-api', setup(builder) {
    builder.onResolve({ filter: /^@dcloudio\/uni-app$|^@\/stores(?:\/user)?$|^@\/common\/api\// }, args => ({ path: args.path, namespace: 'fixture' }));
    builder.onResolve({ filter: /^@\/utils\// }, args => ({ path: `${process.cwd()}/src/${args.path.slice(2)}.ts` }));
    builder.onResolve({ filter: /^@\/sdk\/ring-ble$/ }, () => ({ path: 'protocol', namespace: 'fixture' }));
    builder.onLoad({ filter: /.*/, namespace: 'fixture' }, args => ({ contents:
      args.path === '@dcloudio/uni-app' ? 'export const onShow=()=>{};' :
      args.path === '@/stores/user' ? 'export const useUserStore=()=>globalThis.__stabilityUser;' :
      args.path === '@/stores' ? 'export const useRingStore=()=>({});' :
      args.path === 'protocol' ? 'export const resolveRingProtocol=()=>"legacy";' :
      ['getSleepOverview','getSleepSegment','getVitalSign','getMotionOverview','getGoalInfo','getHealthSummary'].map(name => `export const ${name}=(...args)=>globalThis.__stabilityApi('${name}',...args);`).join('\n')
    }));
  } }]
});
const { useBodyRecords, useSleepReview, useHealthSummarySnapshot, localDate } = await import('../node_modules/.cache/v13-stability-check.mjs');
const defaults = () => { api = { getSleepOverview: async () => ({ sleepDuration: 380 }), getSleepSegment: async ({ date }) => ({ startTime: date + ' 00:30:00', endTime: date + ' 06:50:00' }), getVitalSign: async () => ({ heartRateAvg: 62 }), getMotionOverview: async () => ({ step: 0 }), getGoalInfo: async () => ({ sleepHour: 8 }), getHealthSummary: async () => ({ habitScore: { score: 72 } }) }; };
defaults();
let scope = effectScope();
const body = scope.run(useBodyRecords);
const p1 = body.load(); assert.equal(body.load(), p1, 'Deduplicated callers await the actual in-flight request'); await p1;
assert.equal(body.activity.value.step, 0); assert.equal(body.goal.value, 480);
api.getSleepOverview = async () => { throw Error('temporary'); }; api.getGoalInfo = async () => { throw Error('temporary'); };
await body.load(); assert.equal(body.sleep.value.sleepDuration, 380, 'Same-date transient failure retains the successful snapshot'); assert.equal(body.goal.value, 480); assert.equal(body.failed.value.goal, true); assert.match(body.error.value, /更新失败/);
const oldDay = deferred();
api.getSleepOverview = ({ date }) => date === '2026-10-20' ? oldDay.promise : Promise.resolve({ sleepDuration: 420 });
body.date.value = '2026-10-20'; const oldLoad = body.load(); assert.deepEqual(body.sleep.value, {}, 'A different day is cleared synchronously'); await tick();
body.date.value = '2026-10-21'; await body.load(); oldDay.resolve({ sleepDuration: 100 }); await oldLoad;
assert.equal(body.sleep.value.sleepDuration, 420, 'Older date cannot overwrite a newer date');
user.token = ''; assert.deepEqual(body.sleep.value, {}, 'Logout clears data even when user ID remains'); assert.equal(body.goal.value, null);
user.token = 'fixture-token-a'; await body.load();
const late = deferred(); api.getSleepOverview = () => late.promise; body.date.value = '2026-10-22'; const dying = body.load(); await tick(); scope.stop(); late.resolve({ sleepDuration: 500 }); await dying; assert.deepEqual(body.sleep.value, {}, 'Unmount invalidates writes');

defaults(); scope = effectScope(); const date = ref('2026-10-25'); const review = scope.run(() => useSleepReview(() => date.value));
api.getSleepSegment = async ({ date }) => { if (date === '2026-10-21') throw Error('segment unavailable'); return { startTime: date + ' 00:30:00', endTime: date + ' 06:50:00' }; };
await review.load(); assert.equal(review.rows.value.length, 7); assert.equal(review.rows.value.filter(row => row.minutes === 380 && !row.failed).length, 7, 'A failed segment must not discard a valid sleep duration'); assert.equal(review.rows.value.find(row => row.date === '2026-10-21').intervalFailed, true);
const oldReview = deferred(); api.getSleepOverview = () => oldReview.promise; const reviewPending = review.load(); await tick(); api.getSleepOverview = async () => ({ sleepDuration: 440 }); date.value = '2026-10-26'; await review.load(); oldReview.resolve({ sleepDuration: 100 }); await reviewPending;
assert.equal(review.rows.value.at(-1).date, '2026-10-26'); assert.equal(review.rows.value[0].minutes, 440);
user.token = ''; assert.deepEqual(review.rows.value, [], 'Logout clears mounted/hidden trends immediately'); scope.stop();

defaults(); user.token = 'fixture-token-a'; user.userInfo.id = 'a';
const day = localDate(), keyA = 'qkeer:health-summary:v2:a', keyB = 'qkeer:health-summary:v2:b';
storage.set('qkeer:health-summary:a', { habitScore: { score: 99 } });
storage.set(keyA, { userId: 'a', day, savedAt: Date.now() - 6 * 60 * 1000, summary: { habitScore: { score: 99 } } });
scope = effectScope(); const report = scope.run(useHealthSummarySnapshot); assert.equal(report.summary.value, undefined, 'Expired and undated legacy scores cannot be restored');
await report.load(); assert.equal(report.summary.value.habitScore.score, 72); assert.ok(report.updatedAt.value > 0);
api.getHealthSummary = async () => { throw Error('network unavailable'); }; await report.load(); assert.equal(report.summary.value.habitScore.score, 72); assert.match(report.error.value, /更新失败/);
const previousAccount = deferred(); api.getHealthSummary = () => previousAccount.promise; const accountPending = report.load(); await tick(); api.getHealthSummary = async () => ({ habitScore: { score: 42 } });
user.userInfo.id = 'b'; assert.equal(report.summary.value, undefined, 'Account switch clears old score immediately'); await report.load(); previousAccount.resolve({ habitScore: { score: 99 } }); await accountPending;
assert.equal(report.summary.value.habitScore.score, 42); assert.equal(storage.get(keyB).summary.habitScore.score, 42, 'Late old account result never enters the new account cache'); assert.equal(storage.get(keyA).summary.habitScore.score, 72);
user.token = ''; assert.equal(report.summary.value, undefined); assert.equal(report.updatedAt.value, 0); scope.stop();
assert.ok([...storage.keys()].every(key => !key.includes('fixture-token')), 'Session credentials are never cache keys');
console.log('V13 data stability passed: awaitable deduplication, transient failures, date races, logout, unmount, partial sleep data, report cache age and cross-account writes.');
