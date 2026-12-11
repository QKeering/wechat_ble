<script setup lang="ts">
import '@/pagesA/mines/i18n/pack';
import { useI18n } from '@/i18n';
const { t } = useI18n();
const go=(url:string)=>uni.navigateTo({url});
const records=()=>uni.switchTab({url:'/pages/health/health'});
</script>
<template><view><text class="heading">{{ t('这次资料范围，') }}<br/>{{ t('需要重新确认。') }}</text><text class="copy">{{ t('本次服务身份或可用范围尚未确认，未继续打开旧入口。请核对账号、服务资格或网络状态；基础记录与解释仍可使用。') }}</text><button class="primary" @tap="go('/pagesA/mines/metricDefinitions')">{{ t('回到基础解释 →') }}</button><button class="row" @tap="go('/pages/login/login')"><text>{{ t('确认账户身份') }}</text><uv-icon name="arrow-right" size="13" color="#225b83"/></button><button class="row" @tap="go('/pagesA/mines/aiService')"><text>{{ t('查看服务资格') }}</text><uv-icon name="arrow-right" size="13" color="#225b83"/></button><button class="quiet" @tap="records">{{ t('查看已有身体记录 ›') }}</button></view></template>
<style scoped>.heading{display:block;font-size:var(--v2-heading-size,44rpx);font-weight:400;line-height:1.6;margin:32rpx 0;color:#163348}.copy{display:block;font-size:var(--v2-body-size,32rpx);line-height:1.8;color:#526b7c;margin:28rpx 0}button{background:transparent;color:#163348;font-size:var(--v2-body-size,32rpx);line-height:1.7;min-height:44px;padding:26rpx 0;margin:0;text-align:left}button::after{border:0}.primary{background:#d5e7f3;border-radius:26rpx;text-align:center;padding:24rpx;margin:36rpx 0}.row{display:flex;justify-content:space-between;align-items:center;gap:20rpx;flex-wrap:wrap;min-height:100rpx;box-sizing:border-box;border-bottom:1rpx solid #dce5eb}.quiet{color:#225b83;margin-top:24rpx}</style>
