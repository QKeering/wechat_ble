import { reportDeviceBatteryLog } from '@/common/api/device';
import { getRawBatteryPercent, mapBatteryPercentForDisplay } from '@/utils/batteryDisplay';
import { normalizeDeviceIdentityMac } from '@/utils/deviceIdentityCache';

const BATTERY_LOG_DEDUP_MS = 5 * 1000;
const BATTERY_LOG_CACHE_TTL_MS = 10 * 60 * 1000;
const BATTERY_LOG_CACHE_MAX_COUNT = 300;
const BATTERY_LOG_OUTBOX_STORAGE_KEY = 'qkeer:device-battery-log-outbox';
const BATTERY_LOG_OUTBOX_MAX_COUNT = 50;
const BATTERY_LOG_OUTBOX_TTL_MS = 3 * 24 * 60 * 60 * 1000;
const BATTERY_LOG_RETRY_DELAY_MS = 5 * 1000;

const batteryLogReportCache = new Map<string, number>();
let batteryLogOutboxFlushPromise: Promise<void> | null = null;
let batteryLogOutboxRetryTimer: ReturnType<typeof setTimeout> | null = null;

export interface ReportRealBatteryLogOptions {
  userId?: unknown;
  mac?: unknown;
  battery?: unknown;
  displayBattery?: unknown;
  source?: string;
  recordTime?: string | Date;
  onFailure?: (error: unknown) => void;
}

interface PendingBatteryLog {
  userId: string;
  deviceMac: string;
  realBattery: number;
  displayBattery: number;
  recordTime: string;
  source?: string;
  createdAt: number;
}

const isL19Device = (parsed: Record<string, any>, device: Record<string, any>) =>
  [
    device?.name,
    device?.deviceName,
    device?.model,
    device?.modelKey,
    device?.productName,
    device?.bleName,
    parsed?.deviceName,
    parsed?.name
  ].some((value) => {
    const normalized = String(value || '').toUpperCase().replace(/[^A-Z0-9]/g, '');
    return normalized.includes('QKEERINGL19') || normalized.includes('QKEERL19') || normalized.includes('QKL19');
  });

const getReceivedBatterySource = (parsed: Record<string, any>, device: Record<string, any>, isDirectBatteryPacket: boolean) => {
  const event = isDirectBatteryPacket ? 'received' : 'embedded';
  if (isL19Device(parsed, device)) return `l19-battery-${event}`;
  return `${parsed.protocol || device.protocol || 'legacy'}-battery-${event}`;
};

/** Called only for accepted live packets, never for cached UI battery values. */
export const reportReceivedBatteryLog = (parsed: Record<string, any>, device: Record<string, any>, onFailure?: (error: unknown) => void) => {
  const isDirectBatteryPacket = parsed.type === 'battery';
  // Some RW firmware embeds the current battery in a live summary or health
  // packet instead of replying to the standalone battery command. Require a
  // receive marker and an explicit battery field, so cached UI data is never
  // written as a battery log.
  const isLiveRwEmbeddedBattery = parsed.protocol === 'rw'
    && Boolean(parsed.receivedAt || parsed.parsedAt || parsed.serviceId || parsed.characteristicId)
    && (parsed.battery != null || parsed.batteryLevel != null);
  if (!isDirectBatteryPacket && !isLiveRwEmbeddedBattery) return;
  const raw = parsed.battery ?? parsed.batteryLevel ?? parsed.numericValue ?? parsed.value;
  const fullMac = (value: unknown) => /^[0-9a-f]{2}(:[0-9a-f]{2}){5}$/i.test(String(value || '').trim());
  // RW can expose the stable BLE MAC only in deviceId after connecting. Do not
  // use arbitrary platform ids: only a complete colon-separated MAC is valid.
  const mac = [
    device.advertis?.macInfo,
    device.uniMacId,
    device.mac,
    device.deviceId,
    device.platformDeviceId,
    parsed.advertis?.macInfo,
    parsed.uniMacId,
    parsed.mac,
    parsed.deviceId
  ].find(fullMac);
  if (!mac) return;
  const user = uni.getStorageSync('userInfo') || {};
  if (!uni.getStorageSync('token')) return;
  return reportRealBatteryLog({
    userId: user.id || user.userId || user.user_id || user.uid,
    mac,
    battery: raw,
    // L19's 0x12 response is reported immediately, independently from health
    // history/device sync. The dedicated source makes its real consumption
    // traceable in the backend battery monitor.
    source: getReceivedBatterySource(parsed, device, isDirectBatteryPacket),
    recordTime: new Date(),
    onFailure
  });
};

const normalizeBatteryRecordTime = (value?: string | Date) => {
  if (value instanceof Date) return value.toISOString();
  if (value) return String(value);
  return new Date().toISOString();
};

const normalizeBatteryLogUserId = (value: unknown) => {
  const text = String(value ?? '').trim();
  return text && text !== '0' ? text : '';
};

const getBatteryLogOutbox = (): PendingBatteryLog[] => {
  try {
    const stored = uni.getStorageSync(BATTERY_LOG_OUTBOX_STORAGE_KEY);
    if (!Array.isArray(stored)) return [];
    const now = Date.now();
    return stored.reduce<PendingBatteryLog[]>((entries, item) => {
      const userId = normalizeBatteryLogUserId(item?.userId);
      const deviceMac = normalizeDeviceIdentityMac(item?.deviceMac);
      const realBattery = Number(item?.realBattery);
      const displayBattery = Number(item?.displayBattery);
      const createdAt = Number(item?.createdAt);
      if (!userId || !deviceMac || !Number.isFinite(realBattery) || !Number.isFinite(displayBattery)
        || realBattery < 0 || realBattery > 100 || displayBattery < 0 || displayBattery > 100
        || !Number.isFinite(createdAt) || now - createdAt > BATTERY_LOG_OUTBOX_TTL_MS) {
        return entries;
      }
      entries.push({
        userId,
        deviceMac,
        realBattery: Math.round(realBattery),
        displayBattery: Math.round(displayBattery),
        recordTime: normalizeBatteryRecordTime(item.recordTime),
        source: item.source ? String(item.source) : undefined,
        createdAt
      });
      return entries;
    }, []);
  } catch (_) {
    return [];
  }
};

const saveBatteryLogOutbox = (entries: PendingBatteryLog[]) => {
  try {
    if (entries.length) {
      uni.setStorageSync(BATTERY_LOG_OUTBOX_STORAGE_KEY, entries.slice(0, BATTERY_LOG_OUTBOX_MAX_COUNT));
    } else {
      if (typeof uni.removeStorageSync === 'function') {
        uni.removeStorageSync(BATTERY_LOG_OUTBOX_STORAGE_KEY);
      } else {
        uni.setStorageSync(BATTERY_LOG_OUTBOX_STORAGE_KEY, []);
      }
    }
  } catch (_) {
    // A storage failure must not block the current real-time upload.
  }
};

const savePendingBatteryLog = (entry: PendingBatteryLog) => {
  const existing = getBatteryLogOutbox();
  const isSameEntry = (item: PendingBatteryLog) => item.userId === entry.userId
    && item.deviceMac === entry.deviceMac
    && item.realBattery === entry.realBattery
    && item.displayBattery === entry.displayBattery
    && item.recordTime === entry.recordTime;
  saveBatteryLogOutbox([entry, ...existing.filter((item) => !isSameEntry(item))]);
};

const removePendingBatteryLog = (entry: PendingBatteryLog) => {
  const existing = getBatteryLogOutbox();
  saveBatteryLogOutbox(existing.filter((item) => item.userId !== entry.userId
    || item.deviceMac !== entry.deviceMac
    || item.realBattery !== entry.realBattery
    || item.displayBattery !== entry.displayBattery
    || item.recordTime !== entry.recordTime));
};

const uploadBatteryLog = async (entry: Omit<PendingBatteryLog, 'createdAt'>) => {
  await reportDeviceBatteryLog(
    {
      deviceMac: entry.deviceMac,
      realBattery: entry.realBattery,
      displayBattery: entry.displayBattery,
      recordTime: entry.recordTime,
      source: entry.source,
      ...(entry.userId ? { userId: entry.userId } : {})
    },
    { custom: { toast: false, catch: true } }
  );
};

const flushPendingBatteryLogs = async (userId: string) => {
  if (!userId) return;
  if (batteryLogOutboxFlushPromise) return batteryLogOutboxFlushPromise;
  batteryLogOutboxFlushPromise = (async () => {
    const pending = getBatteryLogOutbox();
    const ownEntries = pending.filter((entry) => entry.userId === userId);
    const otherEntries = pending.filter((entry) => entry.userId !== userId);
    for (let index = 0; index < ownEntries.length; index += 1) {
      try {
        await uploadBatteryLog(ownEntries[index]);
      } catch (_) {
        saveBatteryLogOutbox([...otherEntries, ...ownEntries.slice(index)]);
        schedulePendingBatteryLogRetry(userId);
        return;
      }
    }
    saveBatteryLogOutbox(otherEntries);
  })().finally(() => {
    batteryLogOutboxFlushPromise = null;
  });
  return batteryLogOutboxFlushPromise;
};

const schedulePendingBatteryLogRetry = (userId: string) => {
  if (!userId || batteryLogOutboxRetryTimer) return;
  batteryLogOutboxRetryTimer = setTimeout(() => {
    batteryLogOutboxRetryTimer = null;
    void flushPendingBatteryLogs(userId);
  }, BATTERY_LOG_RETRY_DELAY_MS);
};

const pruneBatteryLogReportCache = (now = Date.now()) => {
  for (const [signature, cachedAt] of batteryLogReportCache) {
    if (now - cachedAt > BATTERY_LOG_CACHE_TTL_MS) {
      batteryLogReportCache.delete(signature);
    }
  }
  if (batteryLogReportCache.size <= BATTERY_LOG_CACHE_MAX_COUNT) return;
  const removeCount = batteryLogReportCache.size - BATTERY_LOG_CACHE_MAX_COUNT;
  Array.from(batteryLogReportCache.keys())
    .slice(0, removeCount)
    .forEach((signature) => batteryLogReportCache.delete(signature));
};

export const reportRealBatteryLog = async (options: ReportRealBatteryLogOptions) => {
  const userId = normalizeBatteryLogUserId(options.userId);
  const deviceMac = normalizeDeviceIdentityMac(options.mac);
  // 101/102 are charging states on some firmware, not percentages.
  const numeric = Number(String(options.battery ?? '').replace('%', '').trim());
  if (options.battery == null || options.battery === '' || !Number.isFinite(numeric) || numeric < 0 || numeric > 100) return false;
  const rawBattery = getRawBatteryPercent(options.battery);
  // The service authenticates the owner from the access token. Local
  // userInfo is restored asynchronously on some Mini Program launches, so a
  // missing cached id must not discard a freshly received RW battery packet.
  if (!deviceMac || rawBattery == null) return false;

  const now = Date.now();
  pruneBatteryLogReportCache(now);
  const realBattery = Math.round(rawBattery);
  const mappedDisplayBattery = options.displayBattery == null
    ? mapBatteryPercentForDisplay(rawBattery) : getRawBatteryPercent(options.displayBattery);
  const displayBattery = mappedDisplayBattery == null ? realBattery : Math.round(mappedDisplayBattery);
  const recordTime = normalizeBatteryRecordTime(options.recordTime);
  // Only queue entries with an explicit owner. The API obtains ownership from
  // the token, while this local scope prevents a prior account's data from
  // being replayed after an account switch.
  if (userId) await flushPendingBatteryLogs(userId);
  const signature = `${userId || 'token'}|${deviceMac}|${realBattery}|${displayBattery}`;
  const cachedAt = batteryLogReportCache.get(signature) || 0;
  if (now - cachedAt < BATTERY_LOG_DEDUP_MS) return false;
  batteryLogReportCache.set(signature, now);
  const pendingEntry = userId ? {
    userId,
    deviceMac,
    realBattery,
    displayBattery,
    recordTime,
    source: options.source,
    createdAt: Date.now()
  } : null;
  // Retain the accepted packet before issuing the network request. A Mini
  // Program can be suspended while the request is in flight.
  if (pendingEntry) savePendingBatteryLog(pendingEntry);

  try {
    await uploadBatteryLog({
      userId,
      deviceMac,
      realBattery,
      displayBattery,
      recordTime,
      source: options.source
    });
    if (pendingEntry) removePendingBatteryLog(pendingEntry);
    return true;
  } catch (error) {
    batteryLogReportCache.delete(signature);
    if (userId) schedulePendingBatteryLogRetry(userId);
    options.onFailure?.(error);
    return false;
  }
};
