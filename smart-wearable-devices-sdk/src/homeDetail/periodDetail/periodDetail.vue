<template>
  <view class="period-detail-page" :class="{'v2-cycle':isV13}">
    <!-- 编辑经期弹窗：置于根节点下，脱离 canvas 层叠上下文 -->
    <EditPeriodModal ref="editModalRef" @save="onSaveEdit" />

    <uv-navbar placeholder left-icon="arrow-left" title="" auto-back>
      <template #center>
        <view class="period-navbar-center">
          <text class="period-navbar-center__title">{{ navbarTitle }}</text>
          <uv-icon name="calendar" size="20" color="#303133" @tap.stop="onCalendarTap" />
        </view>
      </template>
    </uv-navbar>
    <view class="period-detail-body">
      <view class="period-week-card">
        <view class="period-week-row">
          <view
            v-for="cell in weekStrip"
            :key="cell.ymd"
            class="week-cell"
            @tap="onWeekDayTap(cell)"
          >
            <view class="week-cell-inner" :class="{ 'week-cell-inner--today': cell.isToday }">
              <text class="week-cell-label">{{ cell.topLabel }}</text>
              <view
                class="week-num"
                :class="{
                  'week-num--solid': cell.ringStyle === 'solid',
                  'week-num--dashed': cell.ringStyle === 'dashed',
                  'week-num--plain': cell.ringStyle === 'none'
                }"
              >
                <text>{{ cell.dayOfMonth }}</text>
              </view>
            </view>
          </view>
        </view>
      </view>
      <view v-if="showIntroCard" class="period-intro-card">
        <view class="period-intro-text">{{ t('此处仅供回顾已记录的日期，不用于判断排卵或指导避孕。') }}</view>
        <view class="period-intro-footer">
          <view class="intro-more-btn" @tap="onMore">{{ t('了解更多') }}</view>
          <view class="intro-close" @tap="onCloseIntro">×</view>
        </view>
      </view>
      <view class="period-remind-card">
        <view class="section-title">{{ t('经期记录') }}</view>
        <view class="section-content">{{ t('查看和修改已记录的日期及周期长度。') }}</view>
        <button @tap="onEdit">{{ t('编辑经期记录') }}</button>
      </view>

      <view v-if="!isCurrentTemperatureUnsupported()" class="period-temp-card">
        <view class="temp-header">
          <view class="temp-title">
            <text>{{ t('皮肤温度 (℃)') }}</text>
            <text class="temp-info">i</text>
          </view>
          <view class="temp-right-icon"></view>
        </view>
        <view class="temp-score">
          <text class="temp-value">{{ skinTempLatestDisplay }}</text>
          <text class="temp-divider">{{ skinTempSubtext }}</text>
        </view>
        <view class="temp-chart-wrap">
          <l-echart ref="tempChartRef" @finished="initTempChart" class="temp-chart" />
        </view>
      </view>
    </view>
  </view>
</template>

<script setup lang="ts">
import '@/homeDetail/i18n/pack';
import { useI18n } from '@/i18n';
import { useAppearance } from "@/appearance/useAppearance";
const {isV13}=useAppearance();
import { computed, ref, watch } from 'vue';
import { onLoad } from '@dcloudio/uni-app';
import { getGirlHealth, getHealthTempStats } from '@/common/api/homeDetail';
import type { HealthTempStatItem } from '@/types/api/homeDetail';
import { useUserStore } from '@/stores/user';
import { useRingStore } from '@/stores';
import { resolveRingProtocol } from '@/sdk/ring-ble';
import { hasQKeerL19SeDevice } from '@/utils/deviceCapabilities';

import { updateGirlHealth } from '@/common/api/homeDetail';
import { formatBleErrorMessage } from '@/utils/bleError';

const { t } = useI18n();
const userStore = useUserStore();
const ringStore = useRingStore();
const isCurrentRwRing = () =>
  [userStore.deviceInfo, ringStore.deviceInfo, ringStore.boundDevice].some(
    (device) => device && resolveRingProtocol(device as any) === 'rw'
  );
const isCurrentL19SeRing = () =>
  hasQKeerL19SeDevice([userStore.deviceInfo, ringStore.deviceInfo, ringStore.boundDevice]);
const isCurrentTemperatureUnsupported = () => isCurrentRwRing() || isCurrentL19SeRing();
const GIRL_HEALTH_PROFILE_UPDATED_STORAGE_KEY = 'qkeer_girl_health_profile_updated_at';
const GIRL_HEALTH_PROFILE_EXISTS_STORAGE_KEY_PREFIX = 'qkeer_girl_health_profile_exists';
const GIRL_HEALTH_PROFILE_STORAGE_KEY_PREFIX = 'qkeer_girl_health_profile';
const getGirlHealthProfileExistsStorageKey = (userId?: unknown) =>
  `${GIRL_HEALTH_PROFILE_EXISTS_STORAGE_KEY_PREFIX}:${String(userId || 'anonymous')}`;
const getGirlHealthProfileStorageKey = (userId?: unknown) =>
  `${GIRL_HEALTH_PROFILE_STORAGE_KEY_PREFIX}:${String(userId || 'anonymous')}`;
type GirlHealthModel = {
  id?: number;
  userId?: number | string;
  user_id?: number | string;
  birthday?: string;
  birthDay?: string;
  cycleDay?: number | string;
  periodCycle?: number | string;
  menstruationDay?: number | string;
  periodRuntime?: number | string;
  lastMenstruationDate?: string;
  lastPeriodTime?: string | string[];
  cycleRegularity?: string;
  isRuleType?: string;
};

const GIRL_HEALTH_CYCLE_KEYS = [
  'cycleDay',
  'periodCycle',
  'cycleLength',
  'averageCycle',
  'avgCycle',
  'cycleDays',
  'menstrualCycle'
];
const GIRL_HEALTH_MENSTRUAL_LENGTH_KEYS = [
  'menstruationDay',
  'periodRuntime',
  'menstrualDays',
  'periodDays',
  'menstrualLength',
  'menstruationLength',
  'periodLength',
  'duration'
];
const GIRL_HEALTH_LAST_START_KEYS = [
  'lastMenstruationDate',
  'lastMenstruationStartDate',
  'lastMenstrualStartDate',
  'lastMenstrualDate',
  'lastMenstrualTime',
  'lastMenstruationTime',
  'lastMenstruationStartTime',
  'lastMenstrualDateTime',
  'lastPeriodDate',
  'lastPeriodStartDate',
  'lastPeriodStartTime',
  'recentMenstruationDate',
  'menstruationStartDate',
  'menstruationStartTime',
  'periodStartDate',
  'periodStartTime',
  'lastPeriodTimePoint',
  'startDate'
];
const GIRL_HEALTH_PERIOD_LIST_KEYS = [
  'lastPeriodTime',
  'periodDates',
  'menstrualDates',
  'menstruationDates',
  'records'
];

const getFirstGirlHealthValue = (source: any, keys: string[]) => {
  if (!source || typeof source !== 'object') return undefined;
  for (const key of keys) {
    const value = source[key];
    if (value !== undefined && value !== null && value !== '') return value;
  }
  return undefined;
};

const normalizeGirlHealthModel = (source: any): GirlHealthModel => {
  const lastPeriodTime =
    getFirstGirlHealthValue(source, GIRL_HEALTH_PERIOD_LIST_KEYS) ||
    getFirstGirlHealthValue(source, GIRL_HEALTH_LAST_START_KEYS);
  const lastStartValue =
    getFirstGirlHealthValue(source, GIRL_HEALTH_LAST_START_KEYS) ||
    (Array.isArray(lastPeriodTime) ? lastPeriodTime[0] : lastPeriodTime);
  return {
    id: source?.id,
    userId: source?.userId || source?.user_id,
    user_id: source?.user_id || source?.userId,
    birthday: source?.birthday || source?.birthDay || '',
    birthDay: source?.birthDay || source?.birthday || '',
    cycleDay: getFirstGirlHealthValue(source, GIRL_HEALTH_CYCLE_KEYS) as number | string | undefined,
    periodCycle: getFirstGirlHealthValue(source, GIRL_HEALTH_CYCLE_KEYS) as number | string | undefined,
    menstruationDay: getFirstGirlHealthValue(source, GIRL_HEALTH_MENSTRUAL_LENGTH_KEYS) as
      | number
      | string
      | undefined,
    periodRuntime: getFirstGirlHealthValue(source, GIRL_HEALTH_MENSTRUAL_LENGTH_KEYS) as
      | number
      | string
      | undefined,
    lastMenstruationDate: lastStartValue as string,
    lastPeriodTime,
    cycleRegularity: source?.cycleRegularity || source?.isRuleType || '',
    isRuleType: source?.isRuleType || source?.cycleRegularity || ''
  };
};
const getCurrentGirlHealthProfileUserId = (profile?: GirlHealthModel | null) => {
  try {
    const userInfo = uni.getStorageSync('userInfo') || {};
    return (
      profile?.userId ||
      profile?.user_id ||
      modelGirlHealth.value?.userId ||
      modelGirlHealth.value?.user_id ||
      userInfo?.id ||
      userInfo?.userId ||
      userInfo?.user_id ||
      userInfo?.uid
    );
  } catch {
    return profile?.userId || profile?.user_id || modelGirlHealth.value?.userId || modelGirlHealth.value?.user_id;
  }
};
const readLocalGirlHealthProfile = (): GirlHealthModel | null => {
  try {
    const userId = getCurrentGirlHealthProfileUserId();
    if (!userId) return null;
    const cached = uni.getStorageSync(getGirlHealthProfileStorageKey(userId));
    if (!cached) return null;
    const profile = typeof cached === 'string' ? JSON.parse(cached) : cached;
    return profile && typeof profile === 'object' ? normalizeGirlHealthModel(profile) : null;
  } catch {
    return null;
  }
};
const writeLocalGirlHealthProfile = (profile: GirlHealthModel, userId?: unknown) => {
  try {
    const profileUserId = userId || getCurrentGirlHealthProfileUserId(profile);
    if (!profileUserId) return;
    const normalized = normalizeGirlHealthModel({ ...profile, userId: profileUserId, user_id: profileUserId });
    uni.setStorageSync(getGirlHealthProfileExistsStorageKey(profileUserId), true);
    uni.setStorageSync(getGirlHealthProfileStorageKey(profileUserId), normalized);
    uni.setStorageSync(GIRL_HEALTH_PROFILE_UPDATED_STORAGE_KEY, Date.now());
  } catch {
    // 本地缓存失败不影响主流程，接口数据仍然可用。
  }
};
import EditPeriodModal from './components/EditPeriodModal.vue';
import { formatPeriodDateYmd } from '@/utils/periodPhase';

import echarts from '@/utils/echarts';

const PERIOD_INTRO_DISMISSED_KEY = 'periodDetailIntroDismissed';
const LEGACY_PERIOD_PHASE_STORAGE_KEYS = ['menstrual', 'ovulation', 'fertility', 'safe'];

const selectedDate = ref<Date>(startOfLocalDay(new Date()));

const editFormData = ref<{
  startDate: string;
  cycleDays: number;
  periodDays: number;
  id: number;
}>({
  startDate: '',
  cycleDays: 28,
  periodDays: 5,
  id:0
});

const editModalRef = ref<any>(null);


/** 一周 7 格：index 0=今天 -4 … index 4=今天 … index 6=今天 +2；实线/虚线后续接接口，当前写死 */
const WEEK_KEYS = ['@week.sun', '@week.mon', '@week.tue', '@week.wed', '@week.thu', '@week.fri', '@week.sat'];

function startOfLocalDay(d: Date): Date {
  const x = new Date(d);
  x.setHours(0, 0, 0, 0);
  return x;
}

function formatDateYmd(d: Date): string {
  const y = d.getFullYear();
  const m = String(d.getMonth() + 1).padStart(2, '0');
  const day = String(d.getDate()).padStart(2, '0');
  return y + '-' + m + '-' + day;
}

function parseYmdToLocalDate(ymd?: string): Date | null {
  if (!ymd) return null;
  const normalized = formatPeriodDateYmd(ymd);
  if (!normalized) return null;
  const parts = normalized.split('-').map((x) => Number(x));
  if (parts.length !== 3) return null;
  const [y, m, d] = parts;
  if (!Number.isFinite(y) || !Number.isFinite(m) || !Number.isFinite(d)) return null;
  const dt = new Date(y, m - 1, d);
  if (Number.isNaN(dt.getTime())) return null;
  dt.setHours(0, 0, 0, 0);
  return dt;
}

function daysDiff(a: Date, b: Date): number {
  return Math.round((a.getTime() - b.getTime()) / (24 * 60 * 60 * 1000));
}

const weekStrip = computed(() => {
  const center = startOfLocalDay(selectedDate.value);
  const today = startOfLocalDay(new Date());
  const items: {
    ymd: string;
    date: Date;
    dayOfMonth: number;
    topLabel: string;
    isToday: boolean;
    ringStyle: 'none' | 'solid' | 'dashed';
  }[] = [];

  for (let i = 0; i < 7; i++) {
    const d = new Date(center);
    d.setDate(center.getDate() + (i - 4));
    const isToday = d.getTime() === today.getTime();
    const ymd = formatDateYmd(d);
    const w = d.getDay();
    const ringStyle = resolveDayRingStyle(d);
    items.push({
      ymd,
      date: d,
      dayOfMonth: d.getDate(),
      topLabel: isToday ? t('今天') : t(WEEK_KEYS[w]),
      isToday,
      ringStyle
    });
  }
  return items;
});
const tempChartRef = ref();
const tempChartInstance = ref<any>(null);
const showIntroCard = ref(true);
const tempStatsRaw = ref<HealthTempStatItem[]>([]);
const tempStatsLoaded = ref(false);
const modelGirlHealth = ref<GirlHealthModel>({});
/** lastPeriodTime 解析后的经期日期集合 (yyyy-MM-dd) */
const periodDates = ref<Set<string>>(new Set());

function purgeLegacyPeriodPhaseCache() {
  for (const key of LEGACY_PERIOD_PHASE_STORAGE_KEYS) {
    try {
      uni.removeStorageSync(key);
    } catch {
      // Old prediction cache cleanup must never block period record editing.
    }
  }
}

onLoad(() => {
  if (isCurrentL19SeRing()) {
    uni.navigateBack();
    return;
  }
  purgeLegacyPeriodPhaseCache();
  showIntroCard.value = !uni.getStorageSync(PERIOD_INTRO_DISMISSED_KEY);
  void reloadForSelectedDate();
});

const navbarTitle = computed(() => {
  const d = selectedDate.value;
  return t('{month}月{day}日', { month: d.getMonth() + 1, day: d.getDate() });
});

function formatTimeLabel(iso?: string): string {
  if (!iso) return '--';
  const d = new Date(iso);
  if (Number.isNaN(d.getTime())) return '--';
  const h = d.getHours();
  const m = d.getMinutes();
  return String(h).padStart(2, '0') + ':' + String(m).padStart(2, '0');
}

const SKIN_TEMP_TIME_KEYS = [
  'record_time',
  'recordTime',
  'collect_time',
  'collectTime',
  'create_time',
  'createTime',
  'time',
  'datetime',
  'dateTime',
  'date',
  'statDate',
  'newDate'
];

const SKIN_TEMP_VALUE_KEYS = [
  'temperature',
  'skinTemperature',
  'skin_temperature',
  'bodyTemperature',
  'body_temperature',
  'temperatureValue',
  'temp',
  'tempValue',
  'value',
  'newValue',
  'avgValue'
];

function getFirstDefinedValue(payload: Record<string, any>, keys: string[]): unknown {
  for (const key of keys) {
    const value = payload[key];
    if (value !== undefined && value !== null && value !== '') return value;
  }
  return undefined;
}

function normalizeSkinTemperatureValue(value: unknown): number | null {
  const numeric = typeof value === 'number' ? value : Number(String(value ?? '').replace(/[^\d.-]/g, ''));
  if (!Number.isFinite(numeric) || numeric <= 0) return null;
  if (numeric > 600) return Number((numeric / 100).toFixed(1));
  if (numeric > 80) return Number((numeric / 10).toFixed(1));
  return Number(numeric.toFixed(1));
}

function parseSkinTempRows(rows: HealthTempStatItem[]): { record_time: string; temperature: number }[] {
  const out: { record_time: string; temperature: number }[] = [];
  for (const row of rows) {
    if (!row || typeof row !== 'object') continue;
    const payload = row as Record<string, any>;
    const timeValue = getFirstDefinedValue(payload, SKIN_TEMP_TIME_KEYS);
    const temperature = normalizeSkinTemperatureValue(getFirstDefinedValue(payload, SKIN_TEMP_VALUE_KEYS));
    if (temperature == null) continue;
    const recordTime = String(timeValue || formatDateYmd(selectedDate.value));
    out.push({ record_time: recordTime, temperature });
  }
  return out.sort((a, b) => new Date(a.record_time).getTime() - new Date(b.record_time).getTime());
}

const skinTempPoints = computed(() => parseSkinTempRows(tempStatsRaw.value));

const skinTempLatestDisplay = computed(() => {
  const pts = skinTempPoints.value;
  if (!pts.length) return '--';
  return pts[pts.length - 1].temperature.toFixed(1);
});

const skinTempSubtext = computed(() => {
  const n = skinTempPoints.value.length;
  if (!tempStatsLoaded.value) return '';
  if (!n) return t('暂无记录');
  return t('共 {n} 条', { n });
});

function buildSkinTempChartOption() {
  const pts = skinTempPoints.value;
  const labels = pts.map((p) => formatTimeLabel(p.record_time));
  const values = pts.map((p) => p.temperature);

  let yMin = 35.0;
  let yMax = 37.0;
  if (values.length) {
    const lo = Math.min(...values);
    const hi = Math.max(...values);
    if (lo === hi) {
      yMin = Math.round((lo - 0.2) * 10) / 10;
      yMax = Math.round((hi + 0.2) * 10) / 10;
    } else {
      const pad = Math.max(0.05, (hi - lo) * 0.2);
      yMin = Math.floor((lo - pad) * 10) / 10;
      yMax = Math.ceil((hi + pad) * 10) / 10;
    }
  }

  return {
    grid: {
      left: '3%',
      right: '3%',
      bottom: '12%',
      top: '8%',
      containLabel: true
    },
    xAxis: {
      type: 'category',
      data: labels,
      boundaryGap: false,
      axisLine: {
        lineStyle: {
          color: '#ececf1'
        }
      },
      axisTick: {
        show: false
      },
      axisLabel: {
        color: '#9ba0aa',
        fontSize: 10
      }
    },
    yAxis: {
      type: 'value',
      min: yMin,
      max: yMax,
      scale: values.length > 0,
      axisLine: {
        show: false
      },
      axisTick: {
        show: false
      },
      axisLabel: {
        color: '#9ba0aa',
        fontSize: 10
      },
      splitLine: {
        lineStyle: {
          color: '#f3f4f7'
        }
      }
    },
    series: [
      {
        type: 'line',
        data: values,
        smooth: true,
        symbol: 'circle',
        symbolSize: 4,
        lineStyle: {
          color: '#f05f8f',
          width: 2
        },
        itemStyle: {
          color: '#f05f8f'
        }
      }
    ]
  };
}

function applySkinTempChart() {
  const chart = tempChartInstance.value;
  if (!chart) return;
  chart.setOption(buildSkinTempChartOption(), { notMerge: true });
}

watch(skinTempPoints, () => applySkinTempChart(), { deep: true });

function resolveDayRingStyle(d: Date): 'none' | 'solid' | 'dashed' {
  const ymd = formatDateYmd(d);

  if (periodDates.value.has(ymd)) return 'solid';

  return 'none';
}

function getObjectCandidates(source: any, depth = 0): Array<Record<string, any>> {
  if (!source || depth > 4) return [];
  if (Array.isArray(source)) return source.flatMap((item) => getObjectCandidates(item, depth + 1));
  if (typeof source !== 'object') return [];
  const payload = source as Record<string, any>;
  const candidates: Array<Record<string, any>> = [payload];
  for (const key of [
    'data',
    'payload',
    'body',
    'result',
    'profile',
    'info',
    'detail',
    'girlHealth',
    'girlHealthInfo',
    'girlHealthData',
    'userGirlHealth',
    'femaleHealth',
    'periodInfo',
    'health',
    'prediction',
    'analysis'
  ]) {
    const value = payload[key];
    if (value && value !== source) candidates.push(...getObjectCandidates(value, depth + 1));
  }
  for (const key of ['list', 'rows', 'records', 'items']) {
    const value = payload[key];
    if (Array.isArray(value)) candidates.push(...getObjectCandidates(value, depth + 1));
  }
  return candidates;
}

function unwrapHealthTempRows(source: unknown): HealthTempStatItem[] {
  if (Array.isArray(source)) return source as HealthTempStatItem[];
  if (!source || typeof source !== 'object') return [];
  const payload = source as Record<string, any>;
  if (
    SKIN_TEMP_TIME_KEYS.some((key) => payload[key] !== undefined) ||
    SKIN_TEMP_VALUE_KEYS.some((key) => payload[key] !== undefined)
  ) {
    return [payload as HealthTempStatItem];
  }
  for (const key of ['data', 'result', 'rows', 'list', 'records', 'items', 'chartData', 'dataList', 'statList']) {
    const rows = unwrapHealthTempRows(payload[key]);
    if (rows.length) return rows;
  }
  return [];
}

function hasMeaningfulGirlHealthValue(value: unknown): boolean {
  if (value === null || value === undefined || value === '') return false;
  if (Array.isArray(value)) return value.length > 0;
  return true;
}

function getGirlHealthProfileFromSource(source: any): GirlHealthModel | null {
  const candidates = getObjectCandidates(source);
  const profileDateKeys = [...GIRL_HEALTH_LAST_START_KEYS, ...GIRL_HEALTH_PERIOD_LIST_KEYS];
  const profile = candidates.find((payload) =>
    profileDateKeys.some((key) => hasMeaningfulGirlHealthValue(payload[key]))
  );
  return profile ? normalizeGirlHealthModel(profile) : null;
}

function hasResolvablePeriodProfile(profile: GirlHealthModel | null): boolean {
  if (!profile) return false;
  return hasMeaningfulGirlHealthValue(profile.lastPeriodTime) || hasMeaningfulGirlHealthValue(profile.lastMenstruationDate);
}

function normalizePeriodDateList(value: unknown): string[] {
  const normalizeOne = (item: unknown) => {
    if (item && typeof item === 'object') {
      const payload = item as Record<string, any>;
      return formatPeriodDateYmd(
        getFirstGirlHealthValue(payload, [
          ...GIRL_HEALTH_LAST_START_KEYS,
          'date',
          'recordDate',
          'recordTime',
          'record_time',
          'periodDate',
          'menstrualDate',
          'menstruationDate',
          'day',
          'time'
        ]) as any
      );
    }
    return formatPeriodDateYmd(item as any);
  };
  if (Array.isArray(value)) {
    return Array.from(new Set(value.map(normalizeOne).filter(Boolean)));
  }
  const text = String(value || '').trim();
  if (!text) return [];
  if (text.startsWith('[') && text.endsWith(']')) {
    try {
      const parsed = JSON.parse(text);
      if (Array.isArray(parsed)) {
        return normalizePeriodDateList(parsed);
      }
    } catch {
      // 兼容非标准数组字符串，继续按分隔符解析。
    }
  }
  return text
    .split(/[,，\s]+/)
    .map((s: string) => normalizeOne(s.trim().replace(/^['"\[]+|['"\]]+$/g, '')))
    .filter(Boolean);
}

function toPositiveNumber(value: unknown, fallback: number) {
  const numeric = Number(value);
  return Number.isFinite(numeric) && numeric > 0 ? numeric : fallback;
}

async function loadGirlHealthInfo() {
  try {
    const res: any = await getGirlHealth({ date: formatDateYmd(selectedDate.value) });
    const remoteProfile = getGirlHealthProfileFromSource(res);
    const cachedProfile = readLocalGirlHealthProfile();
    const remoteProfileUsable = hasResolvablePeriodProfile(remoteProfile);
    const source = remoteProfileUsable ? remoteProfile : cachedProfile || remoteProfile;
    modelGirlHealth.value = normalizeGirlHealthModel(source || {});
    const hasRemoteProfile = Boolean(remoteProfile && remoteProfileUsable);
    if (hasRemoteProfile) {
      writeLocalGirlHealthProfile(modelGirlHealth.value);
    }
    const dates = normalizePeriodDateList(
      modelGirlHealth.value.lastPeriodTime || modelGirlHealth.value.lastMenstruationDate
    );
    periodDates.value = new Set(dates);
  } catch {
    const cachedProfile = readLocalGirlHealthProfile();
    modelGirlHealth.value = cachedProfile || {};
    periodDates.value = new Set(
      cachedProfile ? normalizePeriodDateList(cachedProfile.lastPeriodTime || cachedProfile.lastMenstruationDate) : []
    );
  }
}

async function loadSkinTempStats() {
  if (isCurrentTemperatureUnsupported()) {
    tempStatsRaw.value = [];
    tempStatsLoaded.value = true;
    return;
  }
  try {
    const rows = await getHealthTempStats({ newDate: formatDateYmd(selectedDate.value) });
    tempStatsRaw.value = unwrapHealthTempRows(rows);
  } catch {
    tempStatsRaw.value = [];
  } finally {
    tempStatsLoaded.value = true;
  }
}

async function reloadForSelectedDate() {
  tempStatsLoaded.value = false;
  await Promise.all([loadGirlHealthInfo(), loadSkinTempStats()]);
}

async function initTempChart() {
  if (!tempChartRef.value) return;
  try {
    const chart = await tempChartRef.value.init(echarts);
    tempChartInstance.value = chart;
    applySkinTempChart();
  } catch (error) {
    console.error('温度图初始化失败', error);
  }
}

function onWeekDayTap(cell: { ymd: string }) {
  const d = parseYmdToLocalDate(cell.ymd);
  if (!d) return;
  selectedDate.value = d;
  void reloadForSelectedDate();
}

function onCalendarTap() {
  uni.showToast({ title: t('日历'), icon: 'none' });
}

function onEdit() {
  // 打开编辑弹窗
  
  const data = modelGirlHealth.value;
  if (data) {
	  const dates = normalizePeriodDateList(data.lastPeriodTime || data.lastMenstruationDate).sort();
	  
	  editFormData.value = {
	    startDate: dates[0] || data.lastMenstruationDate || formatDateYmd(new Date()),
	    cycleDays: toPositiveNumber(data.cycleDay ?? data.periodCycle, 28),
	    periodDays: toPositiveNumber(data.menstruationDay ?? data.periodRuntime, 5),
		id:data.id || 0
	  };
    // editFormData.value = {
    //   startDate: data.predictedCycle.menstrual.start,
    //   cycleDays: daysInclusive(data.predictedCycle.menstrual?.start, data.predictedCycle.luteal?.end) || 28,
    //   periodDays: daysInclusive(data.predictedCycle.menstrual?.start, data.predictedCycle.menstrual?.end) || 5
    // };
  } else {
    editFormData.value = {
      startDate: formatDateYmd(new Date()),
      cycleDays: 30,
      periodDays: 7,
	  id:0
    };
  }
  
  // 打开弹窗
  editModalRef.value?.openModal(editFormData.value);
}
function getDateArray(startDateStr:string, days:number) {
    const result = [];
    // 1. 初始化日期对象 (JS会自动识别 '2026-3-10')
    let currentDate = new Date(startDateStr);

    for (let i = 0; i < days; i++) {
        // 2. 获取年份、月份、日期
        const year = currentDate.getFullYear();
        // 注意：月份需要 +1，且可能需要补零
        const month = String(currentDate.getMonth() + 1).padStart(2, '0');
        // 日期可能需要补零
        const day = String(currentDate.getDate()).padStart(2, '0');

        // 3. 拼接成你想要的格式 (例如：2026-03-10)
        result.push(`${year}-${month}-${day}`);

        // 4. 日期递增 1 天
        currentDate.setDate(currentDate.getDate() + 1);
    }
    return result;
}
async function onSaveEdit(data: { startDate: string; cycleDays: number; periodDays: number ; id:number}) {
  // 保存用户修改的经期信息
  
  // 更新表单数据
  editFormData.value = { ...data };
  const model = modelGirlHealth.value;
  if (!model) {
    uni.showToast({ title: t('未获取到生理周期资料，请刷新后重试'), icon: 'none' });
    return;
  }
  try {
    uni.showLoading({ title: t('提交中...'), mask: true });
	const dates=getDateArray(data.startDate,data.periodDays)
     await updateGirlHealth({
		    birthDay:modelGirlHealth.value.birthDay, //出生日期
		    periodCycle:editFormData.value.cycleDays, //经期周期
		    periodRuntime:editFormData.value.periodDays,//持续天数
		    lastPeriodTime:dates, //月经开始结束周期
		    isRuleType:modelGirlHealth.value.isRuleType, //周期规律
			userId:modelGirlHealth.value.userId,
			id:editFormData.value.id
	 });
    const profileUserId = getCurrentGirlHealthProfileUserId(modelGirlHealth.value);
    if (profileUserId) {
      const profileCache = normalizeGirlHealthModel({
        ...modelGirlHealth.value,
        userId: profileUserId,
        cycleDay: editFormData.value.cycleDays,
        periodCycle: editFormData.value.cycleDays,
        menstruationDay: editFormData.value.periodDays,
        periodRuntime: editFormData.value.periodDays,
        lastMenstruationDate: data.startDate,
        lastPeriodTime: dates
      });
      modelGirlHealth.value = profileCache;
      writeLocalGirlHealthProfile(profileCache, profileUserId);
    }
    uni.hideLoading();
    uni.showToast({ title: t('提交成功'), icon: 'success' });	
      loadGirlHealthInfo()
	

  } catch (err: any) {
    uni.hideLoading();
    uni.showToast({
      title: t(formatBleErrorMessage(err, '提交失败，请重试')),
      icon: 'none',
      duration: 2000
    });
    return;
  }
  // 重新加载数据
  void reloadForSelectedDate();
}

function onMore() {
  uni.showModal({ title: t('经期记录'), content: t('仅供个人回顾，不用于判断排卵或指导避孕。作出医疗决定前请咨询医生。'), showCancel: false });
}

function onCloseIntro() {
  showIntroCard.value = false;
  uni.setStorageSync(PERIOD_INTRO_DISMISSED_KEY, true);
}
</script>

<style scoped lang="scss">
.period-detail-page {
  min-height: 100vh;
  background: #f5f6f8;
  box-sizing: border-box;
}

.period-detail-body {
  padding: 0 24rpx;
  padding-bottom: env(safe-area-inset-bottom);
  box-sizing: border-box;
}

.period-navbar-center {
  display: flex;
  flex-direction: row;
  align-items: center;
  justify-content: center;
  gap: 12rpx;
}

.period-navbar-center__title {
  font-size: 34rpx;
  font-weight: 600;
  color: #303133;
}

.period-week-card {
  background: #fff;
  border-radius: 20rpx;
  padding: 20rpx 12rpx 24rpx;
  margin-bottom: 20rpx;
  box-sizing: border-box;
}

.period-week-row {
  display: flex;
  flex-direction: row;
  align-items: flex-start;
  justify-content: space-between;
}

.week-cell {
  flex: 1;
  display: flex;
  flex-direction: column;
  align-items: center;
  min-width: 0;
}

.week-cell-inner {
  display: flex;
  flex-direction: column;
  align-items: center;
  width: 100%;
  box-sizing: border-box;
}

.week-cell-inner--today .week-cell-label {
  color: #ff4081;
  font-weight: 600;
}

.week-cell-inner--today .week-num--plain text {
  color: #ff4081;
  font-weight: 600;
}

.week-cell-label {
  font-size: 22rpx;
  color: #8a8f99;
  line-height: 1.2;
  margin-bottom: 10rpx;
}

.week-num {
  width: 56rpx;
  height: 56rpx;
  border-radius: 50%;
  display: flex;
  align-items: center;
  justify-content: center;
  box-sizing: border-box;
}

.week-num--plain {
  width: auto;
  height: auto;
  min-width: 56rpx;
  min-height: 56rpx;
  border-radius: 0;
}

.week-num--plain text {
  font-size: 30rpx;
  font-weight: 500;
  color: #1a1a1a;
}

.week-num--solid {
  background: #ff4081;
}

.week-num--solid text {
  font-size: 28rpx;
  font-weight: 600;
  color: #fff;
}

.week-num--dashed {
  border: 2rpx dashed #ff4081;
  background: transparent;
}

.week-num--dashed text {
  font-size: 28rpx;
  font-weight: 600;
  color: #ff4081;
}

.period-intro-card,
.period-remind-card,
.period-temp-card {
  background: #fff;
  border-radius: 20rpx;
  padding: 22rpx 24rpx;
  margin-bottom: 20rpx;
  box-sizing: border-box;
}

.period-intro-card {
  position: relative;
}

.period-intro-text {
  font-size: 24rpx;
  color: #4f5560;
  line-height: 1.5;
  padding-right: 40rpx;
}

.period-intro-footer {
  margin-top: 14rpx;
  display: flex;
  align-items: center;
  justify-content: space-between;
}

.intro-more-btn {
  padding: 10rpx 18rpx;
  border-radius: 999rpx;
  font-size: 22rpx;
  color: #000;
  background: #FFE4EC;
}

.intro-close {
  position: absolute;
  top: 14rpx;
  right: 18rpx;
  font-size: 34rpx;
  color: #8a8f99;
  line-height: 1;
}

.section-title {
  font-size: 30rpx;
  color: #222;
  font-weight: 600;
  margin-bottom: 12rpx;
}

.section-content {
  font-size: 24rpx;
  color: #4f5560;
  line-height: 1.7;
}

.temp-header {
  display: flex;
  align-items: center;
  justify-content: space-between;
}

.temp-title {
  display: flex;
  align-items: center;
  font-size: 30rpx;
  color: #222;
  font-weight: 600;
}

.temp-info {
  margin-left: 10rpx;
  width: 28rpx;
  height: 28rpx;
  border-radius: 50%;
  border: 1px solid #c9cdd5;
  color: #8a8f99;
  font-size: 20rpx;
  line-height: 28rpx;
  text-align: center;
}

.temp-right-icon {
  font-size: 28rpx;
  color: #8a8f99;
}

.temp-score {
  margin-top: 10rpx;
  display: flex;
  align-items: center;
}

.temp-value {
  font-size: 44rpx;
  font-weight: 700;
  color: #222;
}

.temp-divider {
  margin-left: 12rpx;
  font-size: 24rpx;
  color: #9ba0aa;
}

.temp-chart-wrap {
  margin-top: 10rpx;
  width: 100%;
  height: 260rpx;
}

.temp-chart {
  width: 100%;
  height: 100%;
}

/* ── 重要提醒卡片 ── */
.remind-important-card {
  background: #fff;
  border-radius: 20rpx;
  padding: 28rpx 24rpx 12rpx;
  margin-bottom: 20rpx;
  box-sizing: border-box;
}

.remind-important-title {
  font-size: 32rpx;
  font-weight: 700;
  color: #222;
  margin-bottom: 24rpx;
}

.remind-important-item {
  display: flex;
  flex-direction: row;
  align-items: flex-start;
  background: #FFF5F8;
  border-radius: 16rpx;
  border-left: 6rpx solid #9B6CF7;
  padding: 20rpx 20rpx 20rpx 16rpx;
  margin-bottom: 16rpx;
  box-sizing: border-box;
}

.remind-item-icon-wrap {
  margin-right: 16rpx;
  margin-top: 2rpx;
  flex-shrink: 0;
}

.remind-item-content {
  flex: 1;
  display: flex;
  flex-direction: column;
  min-width: 0;
}

.remind-item-title {
  font-size: 28rpx;
  font-weight: 600;
  color: #222;
  margin-bottom: 8rpx;
  line-height: 1.4;
}

.remind-item-desc {
  font-size: 24rpx;
  color: #666;
  line-height: 1.5;
}
</style>

<style scoped>.v2-cycle{background:#f5f9fb!important;color:#24485c}.v2-cycle :deep(.uv-navbar__content){background:#f5f9fb!important}.v2-cycle .period-week-card{box-shadow:none;border:0}.v2-cycle .period-intro-text{font-family:inherit}</style>
