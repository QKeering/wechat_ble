<script setup lang="ts">
import '@/pagesA/mines/i18n/pack';
import {computed,onMounted} from 'vue';
import { useI18n } from '@/i18n';
import HrvPersonalReference from '@/appearance/HrvPersonalReference.vue';
import {useBodyRecords,localDate} from '@/appearance/useBodyRecords';
import {diaryEntryDate} from '@/appearance/diaryDate';
import {dailySleepMinutes,durationText,durationParts,invalidDailySleepMinutes} from '@/appearance/preferences';
import {useRingStore} from '@/stores';
import {resolveRingProtocol} from '@/sdk/ring-ble';
import {isSuspiciousRwSleepRecord} from '@/utils/sleepDataQuality';
const { t } = useI18n();
const props=defineProps<{initialDate?:string}>();
const {date,sleep,loading,failed,load}=useBodyRecords();
date.value=diaryEntryDate(props.initialDate,localDate());
const ring=useRingStore();
const review=computed(()=>invalidDailySleepMinutes(sleep.value.sleepDuration)||isSuspiciousRwSleepRecord({protocol:resolveRingProtocol(ring.boundDevice||ring.deviceInfo||{}),durationMinutes:sleep.value.sleepDuration,awakeCount:sleep.value.awakeCount}));
const minutes=computed(()=>failed.value.sleep||review.value?null:dailySleepMinutes(sleep.value.sleepDuration));
const parts=computed(()=>durationParts(minutes.value));
const go=(url:string)=>uni.navigateTo({url});
const definitions=()=>go(`/pagesA/mines/metricDefinitions?date=${date.value}&metric=sleep`);
const feelings=()=>go(`/pagesA/mines/v2Center?section=feelings&date=${date.value}`);
const history=()=>go(`/homeDetail/sleepPage/sleepPage?selectedDate=${date.value}&selectedDayIndex=3`);
onMounted(load);
</script>
<template><view><text class="copy">{{date}} · {{loading?t('本晚事实正在读取'):minutes!=null?t('本晚事实可用'):t('本晚事实尚未确认')}} · {{ t('参考不足') }}</text><text class="copy">{{ t('本晚睡眠时长') }}</text><view v-if="minutes!=null&&!loading" class="duration"><view><text>{{parts?.hours}}</text><text class="unit">{{ t('小时') }}</text></view><view><text>{{parts?.minutes}}</text><text class="unit">{{ t('分') }}</text></view></view><text v-else class="value">{{loading?t('正在读取…'):failed.sleep?t('本次读取失败'):review?t('记录待核对'):durationText(minutes)}}</text><text class="copy">{{ t('睡眠个人历史参考尚未建立，先不显示“比你平时高或低”。自定睡眠目标与个人历史参考分别核对。') }}</text><HrvPersonalReference :date="date"/><button class="primary" @tap="definitions">{{ t('了解指标含义 →') }}</button><button @tap="feelings">{{ t('记录这一天的感受 ›') }}</button><button @tap="history">{{ t('查看完整睡眠记录与历史 ›') }}</button><button :disabled="loading" @tap="load">{{loading?t('正在读取…'):t('重新读取本晚记录')}}</button><text class="copy">{{ t('睡眠参考与HRV参考分别建立，不以自定睡眠目标代替个人历史。已有记录仍可查看，缺失与待核对数据不补零。') }}</text></view></template>
<style scoped>.duration{display:flex;flex-wrap:wrap;gap:0 16rpx;margin:44rpx 0;font-size:calc(104rpx * var(--v2-text-scale,1));line-height:1.4;color:#163348}.duration>view{display:inline-flex;align-items:baseline;white-space:nowrap}.duration .unit{font-size:var(--v2-caption-size,26rpx);color:#526b7c;margin-left:6rpx}.copy{display:block;font-size:var(--v2-body-size,32rpx);line-height:1.8;color:#526b7c;margin:28rpx 0}.value{display:block;font-size:var(--v2-heading-size,44rpx);line-height:1.6;color:#163348;margin:44rpx 0;overflow-wrap:anywhere}button{font-size:var(--v2-body-size,32rpx);line-height:1.8;color:#225b83;background:transparent;min-height:44px;white-space:normal;text-align:left;margin:26rpx 0}button::after{border:0}.primary{background:#d5e7f3;border-radius:26rpx;padding:24rpx;text-align:center}button[disabled]{opacity:.55}</style>
