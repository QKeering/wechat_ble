<script setup lang="ts">
import '@/pagesA/mines/i18n/pack';
import {ref} from 'vue';
import { useI18n } from '@/i18n';
const { t } = useI18n();
const message=ref('');
const props=defineProps<{date?:string}>();
const feelings=()=>uni.navigateTo({url:`/pagesA/mines/v2Center?section=feelings${props.date?'&date='+encodeURIComponent(props.date):''}`});
const go=(url:string)=>uni.navigateTo({url});
const records=()=>{message.value='';try{if(props.date){uni.setStorageSync('qkeer:v2-body-date',props.date);if(uni.getStorageSync('qkeer:v2-body-date')!==props.date)throw Error();}uni.switchTab({url:'/pages/health/health',fail:()=>{message.value=t('暂未打开已有历史，所选日期保留，请重试');}});}catch{message.value=t('日期交接或页面返回尚未确认，请重试；当前页面保留');}};
</script>
<template><view>
 <text v-if="date" class="copy">{{ t('{date} · 所选日期', { date }) }}</text><text class="heading">{{ t('没有戒指记录，') }}<br/>{{ t('也可以先从自己开始。') }}</text>
 <text class="copy">{{ t('可查看已有历史、记录感受，或了解设备连接与小轻服务。') }}</text>
 <button class="primary" @tap="feelings">{{ t('先记录感受 →') }}</button>
 <button class="row" @tap="go('/pagesA/mines/connectDevice')">{{ t('连接戒指') }} <text>›</text></button>
 <button class="row" @tap="records">{{ t('查看已有历史') }} <text>›</text></button>
 <button class="row" @tap="go('/pagesA/mines/aiService')">{{ t('了解小轻服务') }} <text>›</text></button>
 <text v-if="message" class="copy" role="status">{{message}}</text>
 <text class="copy">{{ t('查看介绍不代表服务已开通；小轻按申请资格开放。没有记录的指标保留为空，不补成0。') }}</text>
</view></template>
<style scoped>
.heading{display:block;font-size:var(--v2-heading-size,44rpx);font-weight:400;line-height:1.6;margin:32rpx 0;color:#163348}.copy{display:block;color:#526b7c;font-size:var(--v2-body-size,32rpx);line-height:1.8;margin:28rpx 0}button{background:transparent;color:#225b83;font-size:var(--v2-body-size,32rpx);line-height:1.7;min-height:44px;padding:24rpx 0;margin:20rpx 0;text-align:left}button::after{border:0}.primary{background:#d5e7f3;border-radius:26rpx;padding:24rpx;text-align:center;margin:36rpx 0}.row{display:flex;justify-content:space-between;gap:24rpx;flex-wrap:wrap;border-bottom:1rpx solid #dce5eb}
</style>
