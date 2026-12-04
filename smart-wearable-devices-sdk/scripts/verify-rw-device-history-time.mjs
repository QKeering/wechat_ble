import assert from 'node:assert/strict';
import { build } from 'esbuild';
import { createRequire } from 'node:module';

process.env.TZ = 'Asia/Shanghai';
const require = createRequire(import.meta.url);
async function load(entry) {
  const result = await build({ entryPoints: [entry], bundle: true, platform: 'node', format: 'cjs', write: false, define: { 'import.meta.env': '{}' } });
  const module = { exports: {} };
  new Function('module', 'exports', 'require', result.outputFiles[0].text)(module, module.exports, require);
  return module.exports;
}
const { parseRwRingData } = await load('src/sdk/ring-ble/rw/parser.ts');
const parse = (hex) => parseRwRingData(Buffer.from(hex, 'hex'));
const night = 'ab11003f07a6050310323090fb420032309f0b47003230ad1b61003230bb2b44003230c93b3a003230d74b39003230e55b35003230f36b33003231017b340032310f8b3900';
const morning = 'ab110015f2dd05031032311d9b660032312bab3400323139bb6200';
const hrv = 'ab1100157d7c050a1032311d9b2e0032312bab2000323139bb2c00';
const steps = 'ab1100a3aebb051a1032313f36000007c7000adb4600f7e7203230bb000000001300001a8800025da03230c9100000000000000000000000003230d7200000000000000000000000003230e5300000000000000000000000003230f3400000000000000000000000003231015000000000000000000000000032310f600000011200017e8e00221dc032311d70000003f4000584d1007e018032312b800000029500039a7a00524d60';
const tail = 'ab110013936f051a103231399000000019000022e500031ce0';
const originalNow = Date.now;
try {
  Date.now = () => Date.parse('2026-09-07T10:00:00+08:00');
  const first = parse(night);
  assert.equal(first.records.length, 10);
  assert.deepEqual(first.records.map(r => r.heartRate), [66,71,97,68,58,57,53,51,52,57]);
  first.records.forEach((r, i) => {
    assert.equal(r.unixTime, Date.parse('2026-09-06T21:00:43+08:00') / 1000 + i * 3600);
    assert.equal(r.timestampSource, 'jl_device_time');
  });
  const second = parse(morning);
  assert.deepEqual(second.records.map(r => r.heartRate), [102,52,98]);
  assert.equal(second.records[0].unixTime, Date.parse('2026-09-07T07:00:43+08:00') / 1000);
  assert.deepEqual(parse(hrv).records.map(r => r.hrv), [46,32,44]);
  const head = parse(steps), continuation = parse(tail);
  assert.equal(head.value, 1991, 'daily total must not include its own hourly increments');
  assert.equal(continuation.value, undefined, 'a continuation is not a replacement daily total');
  const details = [...head.records, ...continuation.records];
  assert.equal(details.reduce((sum, r) => sum + r.stepCount, 0), 1991);
  assert.deepEqual(details.map(r => r.hour), [0,6,7,8,9]);
  assert.ok(details.every(r => r.timestampSource === 'jl_device_time'));
  Date.now = () => Date.parse('2026-09-08T12:00:00+08:00');
  assert.deepEqual(parse(night).records, first.records, 'sync time must not move historical measurements');
  assert.deepEqual(parse(steps).records, head.records, 'a later sync must not move step records to today');
  const invalid = parse('ab110023e05f051a1001502e9a00000f9b0015c83101f16ca001502e8000000d720012c43901ac91c0');
  assert.equal(invalid.records.length, 0, 'invalid clock must not produce phone-dated steps');
  const badHeart = Buffer.from(morning, 'hex');
  badHeart.fill(0, 9, 13); badHeart.fill(0, 15, 19); badHeart.fill(0, 21, 25);
  assert.equal(parseRwRingData(badHeart).records.length, 0);
  const { buildRingHistorySubmitRecords } = await load('src/composables/useRingHistoryUpload.ts');
  const uploaded = buildRingHistorySubmitRecords(details.map(r => ({ ...r, protocol: 'rw' })));
  assert.ok(uploaded.every(r => r.stepCountSource === 'rw_device_hour_increment' && r.rawDataType === 'ab_activity_jl2_device_hour'), 'hourly provenance must reach the backend');
  assert.equal(uploaded.reduce((sum, r) => sum + (r.stepCount || 0), 0), 1991, 'device-hour steps must survive upload filtering');
  const heartUpload = buildRingHistorySubmitRecords(first.records.map(r => ({ ...r, protocol: 'rw' })));
  assert.equal(heartUpload.length, 10);
  assert.equal(heartUpload[0].recordTime, '2026-09-06 21:00:43');
  assert.equal(heartUpload[9].recordTime, '2026-09-07 06:00:43');
  console.log('PASS: D9 night/morning timestamps, HRV, summary/continuation, invalid time, upload and later-sync stability');
} finally { Date.now = originalNow; }
