import {getRawBatteryPercent} from '@/utils/batteryDisplay';
import assert from 'node:assert/strict';
import { effectScope } from 'vue';
import { useUnifiedBatteryDisplay } from '@/composables/useUnifiedBatteryDisplay';

const storage: Record<string, unknown> = {};
(globalThis as any).uni = {
  getStorageSync: (key: string) => storage[key],
  setStorageSync: (key: string, value: unknown) => {
    storage[key] = value;
  },
  removeStorageSync: (key: string) => {
    delete storage[key];
  }
};

const now = Date.now();
const device = { protocol: 'rw', mac: '46:00:00:00:12:D9' };
const createDisplay = (records: Array<Record<string, unknown>>) => {
  const scope = effectScope();
  const display = scope.run(() =>
    useUnifiedBatteryDisplay(
      { userInfo: { id: 6 }, normalizedData: [], receivedData: [], latestMetrics: {}, deviceInfo: device, healthData: {} },
      { deviceInfo: device, normalizedData: [], receivedData: records, latestMetrics: {}, healthData: {} }
    )
  );
  if (!display) throw new Error('battery display scope was not created');
  return { display, dispose: () => scope.stop() };
};

// A private RW reply may retain the pre-charge value briefly. The standard
// Battery Service read in the same round is the actual percentage.
{
  const { display, dispose } = createDisplay([
    {
      type: 'battery',
      protocol: 'rw',
      source: 'standard_ble_battery_service',
      battery: 100,
      value: '100%',
      status: 'normal',
      receivedAt: now
    },
    { type: 'battery', protocol: 'rw', battery: 49, value: '49%', status: 'normal', receivedAt: now + 300 }
  ]);
  assert.equal(display.rawPercent.value, 100);
  assert.equal(display.displayText.value, '100%');
  assert.equal(display.isCharging.value, false);
  dispose();
}

// An explicit later charging state remains meaningful, while the standard
// level continues to provide the percentage for its battery icon.
{
  const { display, dispose } = createDisplay([
    {
      type: 'battery',
      protocol: 'rw',
      source: 'standard_ble_battery_service',
      battery: 88,
      value: '88%',
      status: 'normal',
      receivedAt: now
    },
    {
      type: 'battery',
      protocol: 'rw',
      source: 'standard_ble_battery_power_state',
      battery: 88,
      value: '88%',
      status: '充电中',
      chargingStatus: 1,
      receivedAt: now + 300
    }
  ]);
  assert.equal(display.rawPercent.value, 88);
  assert.equal(display.displayText.value, '充电中');
  assert.equal(display.isCharging.value, true);
  dispose();
}

console.log('PASS: RW standard battery percentage wins over same-round stale proprietary value; newer charge state is retained');

// A later normal measurement must never be interpreted as battery percentage.
{
  const { display, dispose } = createDisplay([
    { type: 'battery', protocol: 'legacy', battery: 35, receivedAt: now + 1000 },
    { type: 'heart_rate', value: 72, receivedAt: now + 2000 },
    { type: 'temperature', metrics: { value: 36.4 }, receivedAt: now + 3000 },
    { type: 'firmware_version', value: '2', receivedAt: now + 4000 }
  ]);
  assert.equal(display.rawPercent.value, 35);
  assert.equal(display.displayText.value, '35%');
  dispose();
}
console.log('PASS: heart rate, temperature and firmware values cannot overwrite battery');

for(const value of [null,undefined,true,false,[],[0],[50],{},'   '])assert.equal(getRawBatteryPercent(value),null);
assert.equal(getRawBatteryPercent(0),0);assert.equal(getRawBatteryPercent('0%'),0);
console.log('PASS: unknown/non-scalar battery values are not coerced into percentages; genuine zero retained');
