import fs from 'node:fs';
import ts from 'typescript';
import assert from 'node:assert/strict';

const source = fs.readFileSync('src/utils/activityDataPolicy.ts', 'utf8');
const compiled = ts.transpileModule(source, {
  compilerOptions: { module: ts.ModuleKind.ESNext, target: ts.ScriptTarget.ES2020 }
}).outputText;
const policy = await import('data:text/javascript;base64,' + Buffer.from(compiled).toString('base64'));

// Arrange: mixed device record carrying activity and vitals/raw fields.
const mixed = {
  recordTime: '2026-12-19 08:00:00',
  stepCount: 123,
  motionIntensity: 4,
  heartRate: 76,
  spo2: 98,
  hrv: 31,
  stress: 20,
  temperature: 36.6,
  sleepState: 2,
  rrIntervals: [800, 810]
};

// Act
const submitRecord = policy.sanitizeActivitySubmitRecord(mixed);
const localRecord = policy.sanitizeActivityLocalRecord(mixed);
const zeroRows = policy.sanitizeActivitySubmitRecords([
  { recordTime: '2026-12-19 08:01:00', stepCount: 0, motionIntensity: 0 },
  { recordTime: '2026-12-19 08:02:00', heartRate: 72, spo2: 97 }
]);

// Assert: only activity fields remain.
assert.deepEqual(submitRecord, {
  recordTime: '2026-12-19 08:00:00',
  stepCount: 123,
  motionIntensity: 4
});
assert.equal(localRecord.heartRate, undefined);
assert.equal(localRecord.stepCount, 123);
assert.equal(zeroRows.length, 0);

// Diagnostic logs must drop samples, raw frames and sensor values recursively.
const sanitizedLog = policy.sanitizeDiagnosticDetails({
  deviceMac: 'aa:bb',
  rawRecordSample: [{ heartRate: 76 }],
  submitRecordSample: [{ heartRate: 76 }],
  rawFrames: [{ rawHex: 'aabb' }],
  summary: { stepCount: 123, heartRate: 76, rrIntervals: [800] }
});
assert.equal(sanitizedLog.rawRecordSample, undefined);
assert.equal(sanitizedLog.submitRecordSample, undefined);
assert.equal(sanitizedLog.rawFrames, undefined);
assert.equal(sanitizedLog.summary.heartRate, undefined);
assert.equal(sanitizedLog.summary.rrIntervals, undefined);
assert.equal(sanitizedLog.summary.stepCount, 123);

// Device and user identifiers must not survive diagnostic sanitization.
const sanitizedIdentifiers = policy.sanitizeDiagnosticDetails({
  deviceId: 'AA:BB:CC:DD:EE:FF',
  deviceMac: 'AA:BB:CC:DD:EE:FF',
  mac: 'AA:BB:CC:DD:EE:FF',
  userId: 42,
  phone: '13800138000',
  canonicalDeviceMac: 'AA:BB:CC:DD:EE:FF',
  boundMac: 'AA:BB:CC:DD:EE:FF',
  deviceMacNorm: 'aabbccddeeff',
  deviceIdentity: 'FF',
  macInfo: 'AA:BB:CC:DD:EE:FF',
  uniMacId: 'AA:BB:CC:DD:EE:FF',
  serialNumber: 'SN123456',
  snapshot: {
    mac: 'AA:BB:CC:DD:EE:FF',
    deviceId: 'AA:BB:CC:DD:EE:FF',
    userInfo: { id: 42, nickName: 'tester', phone: '13800138000' },
    stepCount: 123,
    note: 'connected AA:BB:CC:DD:EE:FF'
  }
});
assert.equal(sanitizedIdentifiers.deviceId, undefined);
assert.equal(sanitizedIdentifiers.deviceMac, undefined);
assert.equal(sanitizedIdentifiers.mac, undefined);
assert.equal(sanitizedIdentifiers.userId, undefined);
assert.equal(sanitizedIdentifiers.phone, undefined);
assert.equal(sanitizedIdentifiers.canonicalDeviceMac, undefined);
assert.equal(sanitizedIdentifiers.boundMac, undefined);
assert.equal(sanitizedIdentifiers.deviceMacNorm, undefined);
assert.equal(sanitizedIdentifiers.deviceIdentity, undefined);
assert.equal(sanitizedIdentifiers.macInfo, undefined);
assert.equal(sanitizedIdentifiers.uniMacId, undefined);
assert.equal(sanitizedIdentifiers.serialNumber, undefined);
assert.equal(sanitizedIdentifiers.snapshot.mac, undefined);
assert.equal(sanitizedIdentifiers.snapshot.deviceId, undefined);
assert.equal(sanitizedIdentifiers.snapshot.userInfo.nickName, undefined);
assert.equal(sanitizedIdentifiers.snapshot.userInfo.phone, undefined);
assert.equal(sanitizedIdentifiers.snapshot.stepCount, 123);
assert.match(sanitizedIdentifiers.snapshot.note, /redacted-mac/);
assert.doesNotMatch(sanitizedIdentifiers.snapshot.note, /AA:BB/);

console.log('PASS activity-only record filtering and diagnostic sanitization');
