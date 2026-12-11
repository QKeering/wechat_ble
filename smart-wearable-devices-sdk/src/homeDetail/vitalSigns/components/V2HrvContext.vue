<script setup lang="ts">
import '@/homeDetail/i18n/pack';
import {computed,ref,watch} from 'vue';
import { useI18n } from '@/i18n';
import HrvPersonalReference from '@/appearance/HrvPersonalReference.vue';
import {validDiaryDate} from '@/appearance/diaryDate';
import {localDate} from '@/appearance/useBodyRecords';
const { t } = useI18n();
const props=defineProps<{data:Record<string,any>}>();
const sourceOpen=ref(false);
const period=computed(()=>{
 const valid=(value:unknown)=>{if(typeof value!=='string'||!/^\d{4}-\d{2}-\d{2}$/.test(value))return false;const parsed=new Date(value+'T12:00:00Z');return Number.isFinite(parsed.getTime())&&parsed.toISOString().slice(0,10)===value;};
 const start=props.data.startDate,end=props.data.endDate;
 return valid(start)&&valid(end)&&start<=end?(start===end?start:t('{start} 至 {end}',{start,end})):t('记录日期尚未确认');
});
const value=computed(()=>{
 if(['proxy','empty'].includes(props.data.displayMode))return null;
 const raw=props.data.newValue;
 if(typeof raw!=='number'&&typeof raw!=='string')return null;
 if(typeof raw==='string'&&!/^\d+(\.\d+)?$/.test(raw.trim()))return null;
 const n=Number(raw);return Number.isFinite(n)&&n>0&&n<=300?n:null;
});
const recordDate=computed(()=>props.data.startDate===props.data.endDate&&validDiaryDate(props.data.startDate,localDate())?props.data.startDate:'');
watch(()=>JSON.stringify([props.data.startDate,props.data.endDate,props.data.displayMode]),()=>{sourceOpen.value=false;});
const definitions=()=>uni.navigateTo({url:'/pagesA/mines/metricDefinitions?metric=hrv'+(recordDate.value?'&date='+encodeURIComponent(recordDate.value):'')});
const feelings=()=>uni.navigateTo({url:'/pagesA/mines/v2Center?section=feelings'+(recordDate.value?'&date='+encodeURIComponent(recordDate.value):'')});
</script>
<template><view class="hrv-context">
 <text class="copy">{{ t('HRV记录') }}</text><text class="copy">{{ t('本次HRV') }}</text>
 <view class="value">{{value==null?'—':value}}<text v-if="value!=null"> ms</text></view>
 <text class="copy">{{data.displayMode==='proxy'?t('当前为心率趋势推算，不能作为实测HRV。'):value==null?t('本次数值尚未确认。'):t('数值来自当前所选记录。')}}</text>
 <HrvPersonalReference v-if="recordDate" :date="recordDate"/>
 <text class="copy">{{ t('单次变化不能直接写成恢复差、激素变化或运动处方。') }}</text>
 <button :aria-expanded="sourceOpen" @tap="sourceOpen=!sourceOpen">{{ t('本次记录与参考依据') }} {{sourceOpen?'⌃':'⌄'}}</button>
 <view v-if="sourceOpen"><text class="copy">{{ t('记录日期：{date}', { date: period }) }}</text><text class="copy">{{ t('单位：毫秒。数值为所选记录最近值，不是个人中位数。未提供同口径参考窗口、有效样本数与质量确认，不使用当天均值代替个人参考。') }}</text></view>
 <button class="primary" @tap="definitions">{{ t('查看定义与依据 →') }}</button>
 <button @tap="feelings">{{recordDate?t('记录这天的感受'):t('选择日期，记录感受')}} ›</button>
 <text class="copy">{{ t('不因一个指标自动派发计划。') }}</text>
</view></template>
<style scoped>
.hrv-context{padding:20rpx 0;color:#163348}.copy{display:block;color:#526b7c;font-size:var(--v2-body-size,30rpx);line-height:1.8;margin:22rpx 0;overflow-wrap:anywhere}.value{font-size:110rpx;line-height:1.4;margin:28rpx 0}.value text{font-size:var(--v2-caption-size,26rpx);color:#526b7c}button{background:transparent;color:#225b83;font-size:var(--v2-body-size,30rpx);line-height:1.7;min-height:44px;padding:22rpx 0;text-align:left;margin:24rpx 0}button::after{border:0}.primary{background:#d5e7f3;border-radius:26rpx;text-align:center;padding:24rpx}
</style>
