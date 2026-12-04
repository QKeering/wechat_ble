import assert from 'node:assert/strict';
import { build } from 'esbuild';
globalThis.__bodyUser = { token: 'offline-test', userInfo: { id: 'account-a' } };
let api = {
  getSleepOverview: async () => ({ sleepDuration: 380 }),
  getVitalSign: async () => ({ heartRateAvg: 62 }),
  getMotionOverview: async () => ({ step: 0 }),
  getGoalInfo: async () => ({ sleepHour: 8 })
};
globalThis.__bodyApi = (name, ...args) => api[name](...args);
await build({
  entryPoints: ['src/appearance/useBodyRecords.ts'], bundle: true, platform: 'node', format: 'esm',
  outfile: 'node_modules/.cache/body-records-check.mjs',
  plugins: [{ name: 'offline-api', setup(builder) {
    builder.onResolve({ filter: /^@dcloudio\/uni-app$|^@\/stores\/user$|^@\/common\/api\// }, args => ({ path: args.path, namespace: 'fixture' }));
    builder.onResolve({ filter: /^@\/utils\/goalSettings$/ }, () => ({ path: `${process.cwd()}/src/utils/goalSettings.ts` }));
    builder.onLoad({ filter: /.*/, namespace: 'fixture' }, args => ({ contents:
      args.path === '@dcloudio/uni-app' ? 'export const onShow=()=>{};' :
      args.path === '@/stores/user' ? 'export const useUserStore=()=>globalThis.__bodyUser;' :
      ['getSleepOverview','getVitalSign','getMotionOverview','getGoalInfo'].map(name => `export const ${name}=(...args)=>globalThis.__bodyApi('${name}',...args);`).join('\n')
    }));
  } }]
});
const { useBodyRecords } = await import('../node_modules/.cache/body-records-check.mjs');
const records = useBodyRecords();
await records.load();
assert.equal(records.sleep.value.sleepDuration, 380);
assert.equal(records.goal.value, 480, 'Use the configured sleep goal');
assert.equal(records.activity.value.step, 0, 'Preserve explicit zero activity');
api.getSleepOverview = async () => { throw Error('offline'); };
api.getVitalSign = async () => ({ heartRateAvg: 65 });
records.date.value = '2026-10-20';
await records.load();
assert.deepEqual(records.sleep.value, {}, 'A failed date query must not retain the previous day');
assert.equal(records.vital.value.heartRateAvg, 65, 'Other successful sections remain usable');
assert.match(records.error.value, /重试/);
let resolve;
api.getSleepOverview = () => new Promise(done => { resolve = done; });
const pending = records.load();
await Promise.resolve(); // Requests are scheduled after their session/date snapshot is captured.
// The production Pinia object stays stable while login fields change.
globalThis.__bodyUser.userInfo.id = 'account-b';
resolve({ sleepDuration: 400 }); await pending;
assert.deepEqual(records.sleep.value, {}, 'A response from a previous account must be discarded');
assert.equal(records.loading.value, false);
console.log('Body record date, missing data, configured goal, partial failure and account-switch checks passed.');

api.getVitalSign=async()=>({heartRateAvg:65});
for(const invalid of [null,[],false,'bad',{code:500,data:{}},{code:200,data:null},{data:[]}]){api.getSleepOverview=async()=>invalid;await records.load();assert.equal(records.failed.value.sleep,true);assert.match(records.error.value,/重试/);assert.equal(records.vital.value.heartRateAvg,65);}
for(const valid of [{},{code:200,data:{}},{result:{sleepDuration:0}}]){api.getSleepOverview=async()=>valid;await records.load();assert.equal(records.failed.value.sleep,false);}
console.log('PASS body responses: malformed success is failed read, explicit empty/zero remains valid; independent sections retained');
