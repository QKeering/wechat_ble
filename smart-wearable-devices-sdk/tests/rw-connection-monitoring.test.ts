import assert from 'node:assert/strict';
import { setupRwConnectionMonitoring, RW_CONNECTION_MONITORING } from '../src/sdk/ring-ble/rw/connectionMonitoring';
import { parseRwKeyFrame, RwKeyFlag } from '../src/sdk/ring-ble/rw/protocol';
import { parseRwRingData } from '../src/sdk/ring-ble/rw/parser';

type Mode = 'ok' | 'ack-only' | 'disabled' | 'wrong-period' | 'write-failed' | 'switch-device' | 'silent' | 'hung-write';
const run = async (mode: Mode, responseMs = 12, totalMs = 250) => {
  const sent: any[] = [];
  const waiters: any[] = [];
  let active = true;
  const emit = (key: number, flag: number, data: number[] = []) => {
    const size = data.length + 3;
    const parsed = parseRwRingData(Uint8Array.from([0xab, 0x11, 0, size, 0, 0, key >> 8, key & 255, flag, ...data]))!;
    for (const item of [...waiters]) if (item.predicate(parsed)) {
      clearTimeout(item.timer); waiters.splice(waiters.indexOf(item), 1); item.resolve(parsed);
    }
  };
  const startedAt = Date.now();
  const summary = await setupRwConnectionMonitoring({
    active: () => active,
    log: () => {},
    wait: (predicate, timeoutMs) => new Promise((resolve, reject) => {
      const item: any = { predicate, resolve };
      item.timer = setTimeout(() => { waiters.splice(waiters.indexOf(item), 1); reject(new Error('No matching readback')); }, timeoutMs);
      waiters.push(item);
    }),
    send: async (bytes, label) => {
      assert(active, 'No commands may be sent after a device switch');
      const frame = parseRwKeyFrame(bytes)!;
      sent.push({ key: frame.key, flag: frame.flag, data: Array.from(frame.data), label });
      if (mode === 'hung-write') return new Promise(() => {});
      if (mode === 'write-failed') throw new Error('write failed');
      if (mode === 'silent') return;
      if (frame.flag === RwKeyFlag.Update) {
        assert.deepEqual(Array.from(frame.data), [1, 0, 0, 23, 59, 60]);
        emit(frame.key, 0);
        if (mode === 'switch-device') active = false;
      } else {
        // Unrelated packets and an empty update ACK cannot satisfy READ.
        emit(0x0505, 0x10);
        emit(frame.key, 0);
        if (mode !== 'ack-only') emit(frame.key, 0x10, [mode === 'disabled' ? 0 : 1, 0, 0, 23, 59, mode === 'wrong-period' ? 30 : 60]);
      }
    }
  }, { responseMs, totalMs });
  return { summary, sent, elapsedMs: Date.now() - startedAt };
};

const success = await run('ok');
assert.equal(success.summary.verified, true);
assert.equal(success.sent.length, 8);
assert.deepEqual(success.sent.map(item => item.key), RW_CONNECTION_MONITORING.flatMap(item => [item.key, item.key]));
assert(success.summary.results.every(item => item.acknowledged && item.verified));
for (const mode of ['ack-only', 'disabled', 'wrong-period', 'write-failed', 'silent', 'hung-write'] as Mode[]) {
  const result = await run(mode);
  assert.equal(result.summary.verified, false, mode);
  assert.equal(result.summary.status, 'unconfirmed', mode);
  assert(result.elapsedMs < 1000, `${mode} must be bounded`);
}
const switched = await run('switch-device');
assert.equal(switched.summary.verified, false);
assert.equal(switched.sent.length, 1);
const deadline = await run('silent', 20, 25);
assert.equal(deadline.summary.verified, false);
assert(deadline.sent.length < 8);
console.log('RW connection monitoring: 60-minute config, readback verification, ACK-only/mismatch, bounded failure and device-switch isolation PASS');
