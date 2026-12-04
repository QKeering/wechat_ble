import { computed, onScopeDispose, ref, watch, type ComputedRef } from 'vue';
import { batteryDisplayCacheRevision, readBatteryDisplayCache, writeBatteryDisplayCache } from '@/utils/batteryCache';
import {
  formatBatteryStatusForDisplay,
  getRawBatteryPercent,
  isBatteryChargedLike,
  isBatteryChargingLike
} from '@/utils/batteryDisplay';
import { getBoundRingIdentity } from '@/utils/ringBinding';

type StoreLike = Record<string, any>;

const getBatteryValue = (item: Record<string, any> | null | undefined) =>
  item?.metrics?.battery ??
  item?.metrics?.batteryLevel ??
  item?.metrics?.battery_level ??
  item?.metrics?.batteryValue ??
  item?.metrics?.batteryPercent ??
  item?.metrics?.battery_percent ??
  item?.metrics?.value ??
  item?.battery ??
  item?.batteryLevel ??
  item?.battery_level ??
  item?.batteryValue ??
  item?.batteryPercent ??
  item?.battery_percent ??
  item?.numericValue ??
  item?.value;

const getBatteryStatus = (item: Record<string, any> | null | undefined) => {
  // RW Battery Power State can carry both `chargingStatus: 1` and a readable
  // `status: '充电中'`. Prefer text first; otherwise map the protocol code so
  // it is never treated as a literal, non-charging string such as "1".
  const textStatus =
    item?.metrics?.chargingStatusText ??
    item?.metrics?.chargeStatusText ??
    item?.metrics?.batteryStatus ??
    item?.chargingStatusText ??
    item?.chargeStatusText ??
    item?.batteryStatus ??
    item?.status;
  if (textStatus != null && String(textStatus).trim() !== '') return textStatus;

  const statusCode = item?.metrics?.chargingStatus ?? item?.chargingStatus;
  if((typeof statusCode!=='number'&&typeof statusCode!=='string')||String(statusCode).trim()==='')return undefined;
  if (Number(statusCode) === 1) return '充电中';
  if (Number(statusCode) === 2) return '已充满';
  if (Number(statusCode) === 0) return '未充电';
  return statusCode;
};

const normalizeObservedAt = (value: unknown) => {
  if (value == null || value === '') return 0;
  if (typeof value === 'string' && !/^\d+(?:\.\d+)?$/.test(value.trim())) {
    const parsed = Date.parse(value);
    return Number.isFinite(parsed) ? parsed : 0;
  }
  const numeric = Number(value);
  if (!Number.isFinite(numeric) || numeric <= 0) return 0;
  return numeric < 1e11 ? Math.floor(numeric * 1000) : Math.floor(numeric);
};

const getPacketObservedAt = (item: Record<string, any> | null | undefined) =>
  normalizeObservedAt(
    item?.collectedAt ??
      item?.receivedAt ??
      item?.timestamp ??
      item?.updatedAt ??
      item?.raw?.receivedAt ??
      item?.raw?.timestamp
  );

const MEASUREMENT_SOURCE_TYPES = new Set([
  'active_measure',
  'active_OxyGenMeasure',
  'active_Temperature',
  'qkeer_v2_health',
  'qkeer_v2_heartbeat',
  'rw_health_data'
]);

const hasMeasurementValue = (item: Record<string, any>) => {
  const metrics = item?.metrics || item;
  if (item?.sourceType === 'rw_health_data' && item?.metrics?.name) {
    return item.metrics.value != null || (Array.isArray(item.metrics.data) && item.metrics.data.length > 0);
  }
  return [
    metrics.heartRate,
    metrics.heart_rate,
    metrics.bloodOxygen,
    metrics.spo2,
    metrics.temperature,
    metrics.hrv,
    metrics.stress
  ].some((value) => value != null && value !== '');
};

const getRuntimeDataSources = (userStore: StoreLike, ringStore: StoreLike) => [
  ringStore.normalizedData || [],
  ringStore.receivedData || [],
  userStore.normalizedData || [],
  userStore.receivedData || []
];

// The standard BLE Battery Service reports a percentage only. On RW rings it
// is the authoritative percentage for the same read round: the proprietary
// command can return a stale value shortly after the ring leaves its charger.
// A newer explicit charge-state packet may still supply charging information.
const getBatteryPacketSource = (item: Record<string, any>) => item?.source ?? item?.raw?.source;
const getBatteryPacketProtocol = (item: Record<string, any>) => item?.protocol ?? item?.raw?.protocol;
const isRwStandardBatteryFallback = (item: Record<string, any>) =>
  getBatteryPacketProtocol(item) === 'rw' && getBatteryPacketSource(item) === 'standard_ble_battery_service';
const RW_STANDARD_BATTERY_SAME_ROUND_WINDOW_MS = 2 * 60 * 1000;
const isRwProprietaryBatteryPacket = (item: Record<string, any>) =>
  getBatteryPacketProtocol(item) === 'rw' && !isRwStandardBatteryFallback(item);
const isRwProprietaryChargeState = (item: Record<string, any>) =>
  isRwProprietaryBatteryPacket(item) &&
  (isBatteryChargingLike(getBatteryValue(item), getBatteryStatus(item)) ||
    isBatteryChargedLike(getBatteryValue(item), getBatteryStatus(item)));

const findLatestBatteryPacket = (userStore: StoreLike, ringStore: StoreLike) => {
  const sources = getRuntimeDataSources(userStore, ringStore);
  let latestTimedPacket: { item: Record<string, any>; observedAt: number; sourceIndex: number; itemIndex: number } | null = null;
  let latestUntimedPacket: { item: Record<string, any>; sourceIndex: number; itemIndex: number } | null = null;
  let latestRwStandardBatteryTimed: { item: Record<string, any>; observedAt: number; sourceIndex: number; itemIndex: number } | null = null;
  let latestRwChargeStateTimed: { item: Record<string, any>; observedAt: number; sourceIndex: number; itemIndex: number } | null = null;
  let latestRwChargeStateUntimed: { item: Record<string, any>; sourceIndex: number; itemIndex: number } | null = null;

  for (let sourceIndex = 0; sourceIndex < sources.length; sourceIndex += 1) {
    const source = sources[sourceIndex];
    if (!Array.isArray(source)) continue;
    for (let itemIndex = 0; itemIndex < source.length; itemIndex += 1) {
      const rawItem = source[itemIndex];
      const item = rawItem as Record<string, any>;
      const type = item?.type || item?.dataType || item?.sourceType;
      // A generic measurement `value` (for example heart rate 72) is not a
      // battery percentage. Only battery packets or explicit battery fields
      // can participate in battery source selection.
      const hasExplicitBattery = [item, item?.metrics].some(fields => fields &&
        ['battery', 'batteryLevel', 'battery_level', 'batteryValue', 'batteryPercent', 'battery_percent']
          .some(key => fields[key] != null && fields[key] !== ''));
      if (type !== 'battery' && !hasExplicitBattery) continue;
      const value = getBatteryValue(item);
      const status = getBatteryStatus(item);
      const isBatteryState = isBatteryChargingLike(value, status) || isBatteryChargedLike(value, status);
      if (type !== 'battery' && type !== 'firmware_version' && getRawBatteryPercent(value) == null && !isBatteryState) {
        continue;
      }
      if (getRawBatteryPercent(value) == null && !isBatteryState) continue;

      const observedAt = getPacketObservedAt(item);
      if (observedAt > 0) {
        const isNewer =
          !latestTimedPacket ||
          observedAt > latestTimedPacket.observedAt ||
          (observedAt === latestTimedPacket.observedAt &&
            (sourceIndex > latestTimedPacket.sourceIndex ||
              (sourceIndex === latestTimedPacket.sourceIndex && itemIndex > latestTimedPacket.itemIndex)));
        if (isNewer) latestTimedPacket = { item, observedAt, sourceIndex, itemIndex };
        const isNewerRwStandardBattery =
          isRwStandardBatteryFallback(item) &&
          (!latestRwStandardBatteryTimed ||
            observedAt > latestRwStandardBatteryTimed.observedAt ||
            (observedAt === latestRwStandardBatteryTimed.observedAt &&
              (sourceIndex > latestRwStandardBatteryTimed.sourceIndex ||
                (sourceIndex === latestRwStandardBatteryTimed.sourceIndex && itemIndex > latestRwStandardBatteryTimed.itemIndex))));
        if (isNewerRwStandardBattery) latestRwStandardBatteryTimed = { item, observedAt, sourceIndex, itemIndex };
        const isNewerRwChargeState =
          isRwProprietaryChargeState(item) &&
          (!latestRwChargeStateTimed ||
            observedAt > latestRwChargeStateTimed.observedAt ||
            (observedAt === latestRwChargeStateTimed.observedAt &&
              (sourceIndex > latestRwChargeStateTimed.sourceIndex ||
                (sourceIndex === latestRwChargeStateTimed.sourceIndex && itemIndex > latestRwChargeStateTimed.itemIndex))));
        if (isNewerRwChargeState) latestRwChargeStateTimed = { item, observedAt, sourceIndex, itemIndex };
        continue;
      }

      const isNewerUntimed =
        !latestUntimedPacket ||
        sourceIndex > latestUntimedPacket.sourceIndex ||
        (sourceIndex === latestUntimedPacket.sourceIndex && itemIndex > latestUntimedPacket.itemIndex);
      if (isNewerUntimed) latestUntimedPacket = { item, sourceIndex, itemIndex };

      const isNewerRwChargeStateUntimed =
        isRwProprietaryChargeState(item) &&
        (!latestRwChargeStateUntimed ||
          sourceIndex > latestRwChargeStateUntimed.sourceIndex ||
          (sourceIndex === latestRwChargeStateUntimed.sourceIndex && itemIndex > latestRwChargeStateUntimed.itemIndex));
      if (isNewerRwChargeStateUntimed) latestRwChargeStateUntimed = { item, sourceIndex, itemIndex };
    }
  }

  // A normal RW proprietary percentage is occasionally stale after leaving the
  // charger.  The standard Battery Service is read in the same command round;
  // keep that percentage for two minutes even if a later stale proprietary
  // packet arrives. Explicit charge-state packets remain authoritative because
  // the standard level characteristic has no charging flag.
  if (
    latestRwStandardBatteryTimed &&
    (!latestTimedPacket ||
      latestRwStandardBatteryTimed.observedAt >= latestTimedPacket.observedAt - RW_STANDARD_BATTERY_SAME_ROUND_WINDOW_MS) &&
    (!latestRwChargeStateTimed || latestRwChargeStateTimed.observedAt <= latestRwStandardBatteryTimed.observedAt)
  ) {
    return latestRwStandardBatteryTimed.item;
  }
  if (
    latestRwChargeStateTimed &&
    (!latestTimedPacket || latestRwChargeStateTimed.observedAt >= latestTimedPacket.observedAt)
  ) {
    return latestRwChargeStateTimed.item;
  }
  if (latestTimedPacket) return latestTimedPacket.item;
  return latestRwChargeStateUntimed?.item || latestUntimedPacket?.item || null;
};

const findLatestMeasurementObservedAt = (userStore: StoreLike, ringStore: StoreLike) => {
  let latest = 0;
  const sources = getRuntimeDataSources(userStore, ringStore);
  for (const source of sources) {
    if (!Array.isArray(source)) continue;
    for (const rawItem of source) {
      const item = rawItem as Record<string, any>;
      const type = item?.sourceType || item?.type || item?.dataType;
      if (!MEASUREMENT_SOURCE_TYPES.has(String(type || '')) || !hasMeasurementValue(item)) continue;
      latest = Math.max(latest, getPacketObservedAt(item));
    }
  }
  return latest;
};

const firstBatteryValue = (...values: unknown[]) =>
  values.find((value) => getRawBatteryPercent(value) != null || isBatteryChargingLike(value) || isBatteryChargedLike(value));

const firstBatteryStatus = (...values: unknown[]) =>
  values.find((value) => value != null && String(value).trim() !== '');

const getUserId = (userStore: StoreLike) => {
  const info = (userStore.userInfo || {}) as Record<string, any>;
  return String(info.id || info.user_id || info.userId || info.uid || userStore.userId || 'anonymous');
};

const getMac = (userStore: StoreLike, ringStore: StoreLike) =>
  getBoundRingIdentity(ringStore.deviceInfo as Record<string, any> | null | undefined) ||
  getBoundRingIdentity(userStore.deviceInfo as Record<string, any> | null | undefined) ||
  userStore.normalMac ||
  userStore.iosMacId ||
  '';

export type UnifiedBatteryDisplay = {
  rawValue: ComputedRef<unknown>;
  rawPercent: ComputedRef<number | null>;
  status: ComputedRef<unknown>;
  displayText: ComputedRef<string>;
  isCharging: ComputedRef<boolean>;
  observedAt: ComputedRef<number>;
  userId: ComputedRef<string>;
  mac: ComputedRef<string>;
};

/**
 * Canonical battery source shared by home, mine and device-info pages.
 * Only global ring/user stores participate in source selection, so a page-local
 * stale snapshot can no longer override the value displayed on one page.
 */
export const useUnifiedBatteryDisplay = (userStore: StoreLike, ringStore: StoreLike): UnifiedBatteryDisplay => {
  const userId = computed(() => getUserId(userStore));
  const mac = computed(() => getMac(userStore, ringStore));
  const latestPacket = computed(() => findLatestBatteryPacket(userStore, ringStore));
  const batteryObservedAt = computed(() => getPacketObservedAt(latestPacket.value));
  const measurementObservedAt = computed(() => findLatestMeasurementObservedAt(userStore, ringStore));

  // Date.now() is not reactive. Without a clock dependency, an expired
  // "charging" cache remains visible forever while the user stays on the page.
  const cacheExpiryClock = ref(Date.now());
  const cacheExpiryTimer = setInterval(() => {
    cacheExpiryClock.value = Date.now();
  }, 10 * 1000);
  onScopeDispose(() => clearInterval(cacheExpiryTimer));

  const sourceValue = computed(() =>
    firstBatteryValue(
      getBatteryValue(latestPacket.value),
      ringStore.latestMetrics?.battery,
      userStore.latestMetrics?.battery,
      getBatteryValue(ringStore.deviceInfo),
      getBatteryValue(userStore.deviceInfo),
      ringStore.healthData?.battery,
      userStore.healthData?.battery
    )
  );

  const sourceStatus = computed(() =>
    isRwStandardBatteryFallback(latestPacket.value || {})
      ? getBatteryStatus(latestPacket.value) || '未充电'
      : firstBatteryStatus(
          getBatteryStatus(latestPacket.value),
          ringStore.latestMetrics?.chargingStatusText,
          ringStore.latestMetrics?.batteryStatus,
          ringStore.latestMetrics?.chargingStatus,
          userStore.latestMetrics?.chargingStatusText,
          userStore.latestMetrics?.batteryStatus,
          userStore.latestMetrics?.chargingStatus,
          getBatteryStatus(ringStore.deviceInfo),
          getBatteryStatus(userStore.deviceInfo),
          ringStore.healthData?.chargingStatusText,
          ringStore.healthData?.batteryStatus,
          userStore.healthData?.chargingStatusText,
          userStore.healthData?.batteryStatus
        )
  );

  // 戒指在充电座上无法执行佩戴测量。如果在“充电中”回包之后又收到有效
  // 实时测量数据，可以确定戒指已经离开充电器，立即清除旧充电状态。
  const chargingSupersededByMeasurement = computed(
    () =>
      isBatteryChargingLike(sourceValue.value, sourceStatus.value) &&
      measurementObservedAt.value > 0 &&
      (batteryObservedAt.value <= 0 || measurementObservedAt.value > batteryObservedAt.value)
  );
  const runtimeStatus = computed(() => (chargingSupersededByMeasurement.value ? '未充电' : sourceStatus.value));

  const cacheRecord = computed(() => {
    void batteryDisplayCacheRevision.value;
    void cacheExpiryClock.value;
    return readBatteryDisplayCache(userId.value, mac.value);
  });
  const hasRuntimeBatteryValue = computed(() => {
    const percent = getRawBatteryPercent(sourceValue.value);
    return (
      percent != null ||
      isBatteryChargingLike(sourceValue.value, runtimeStatus.value) ||
      isBatteryChargedLike(sourceValue.value, runtimeStatus.value)
    );
  });
  // A local cache is only an offline fallback. Before this check, a previous
  // 100% cache entry could mask a newer device packet (for example RW 92%,
  // which is rendered as 96%) for as long as the cache remained valid.
  const useRuntimeBattery = computed(() => {
    if (!hasRuntimeBatteryValue.value) return false;
    // “充电完成” is a live device state, not a cached percentage. It must
    // immediately replace any stale local value even if device and phone clocks
    // made the cache timestamp appear newer.
    if (isBatteryChargedLike(sourceValue.value, runtimeStatus.value)) return true;
    if (!cacheRecord.value) return true;
    const runtimeObservedAt = batteryObservedAt.value;
    return runtimeObservedAt > 0 && runtimeObservedAt >= Number(cacheRecord.value.updatedAt || 0);
  });
  // Expose the freshest passive/active battery observation so pages can use
  // the command as a low-frequency fallback instead of polling on every show.
  const observedAt = computed(() => Math.max(batteryObservedAt.value, Number(cacheRecord.value?.updatedAt || 0)));
  const status = computed(() => {
    if (useRuntimeBattery.value) return runtimeStatus.value;
    if (cacheRecord.value?.status === 'charging_cache_expired') return '未充电';
    return cacheRecord.value?.status || runtimeStatus.value;
  });

  watch(
    () => {
      const percent = getRawBatteryPercent(sourceValue.value);
      const hasStateOnlyValue =
        isBatteryChargingLike(sourceValue.value, status.value) || isBatteryChargedLike(sourceValue.value, status.value);
      const observedAt = chargingSupersededByMeasurement.value ? measurementObservedAt.value : batteryObservedAt.value;
      return (percent == null && !hasStateOnlyValue) || !mac.value || observedAt <= 0 || !useRuntimeBattery.value
        ? ''
        : `${userId.value}|${mac.value}|${percent == null ? String(sourceValue.value || '') : Math.round(percent)}|${String(
            status.value || ''
          )}|${observedAt}`;
    },
    (signature) => {
      if (!signature) return;
      writeBatteryDisplayCache({
        userId: userId.value,
        mac: mac.value,
        battery: sourceValue.value,
        status: status.value,
        source: chargingSupersededByMeasurement.value ? 'measurement-cleared-charging' : 'unified-battery-display',
        nowMs: chargingSupersededByMeasurement.value ? measurementObservedAt.value : batteryObservedAt.value
      });
    },
    { immediate: true }
  );

  const rawValue = computed(() => {
    const runtimePercent = getRawBatteryPercent(sourceValue.value);
    if (useRuntimeBattery.value && isBatteryChargedLike(sourceValue.value, runtimeStatus.value)) return 100;
    // A 101 charging sentinel carries the state but not a percentage. Retain
    // the latest real percentage for the battery icon instead of turning it
    // into 0% or 100% solely because charging began.
    if (useRuntimeBattery.value && runtimePercent != null) return sourceValue.value;
    return cacheRecord.value?.rawBattery ?? sourceValue.value;
  });
  const rawPercent = computed(() => getRawBatteryPercent(rawValue.value));
  const displayText = computed(
    () =>
      useRuntimeBattery.value
        ? formatBatteryStatusForDisplay(sourceValue.value, status.value, '')
        : cacheRecord.value?.displayText || formatBatteryStatusForDisplay(sourceValue.value, status.value, '')
  );
  const isCharging = computed(() =>
    useRuntimeBattery.value
      ? !chargingSupersededByMeasurement.value &&
          (displayText.value === '充电中' || isBatteryChargingLike(sourceValue.value, status.value))
      : cacheRecord.value
      ? cacheRecord.value.isCharging
      : displayText.value === '充电中' || isBatteryChargingLike(sourceValue.value, status.value)
  );

  return { rawValue, rawPercent, status, displayText, isCharging, observedAt, userId, mac };
};
